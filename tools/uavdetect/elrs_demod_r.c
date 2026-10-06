/* elrs_demod.c — standalone ExpressLRS 2.4GHz (SX1280) LoRa demodulator.
 *
 * Give it an IQ file; it finds every ELRS channel inside the captured band,
 * channelizes them (FFT overlap-save filter bank = LPF + decimate per
 * channel), and demodulates every burst on every channel to its 44 SF5
 * symbols -> 220 gray-decoded payload bits. Does NOT apply the CR_LI
 * de-interleave map (unknown) — outputs the raw post-gray bit field. That map
 * is the only missing stage between these bits and the OTA payload.
 *
 * Input: SigMF (.sigmf-data / .sigmf-meta: sample rate, centre frequency and
 * datatype ci16_le / cf32_le read from the meta) or a raw interleaved file
 * (.sc16 = int16 I,Q,...; .cf32 = float I,Q,...) with -s/-f given.
 * The file is streamed in segments, so multi-GB 61.44 MSPS captures are fine.
 *
 * Verified logic ported from BEAE/uav/uav_elrs (fhss.py, lora.py): LCG+
 * Fisher-Yates hop table, dechirp (matched filter), gray decode.
 *
 * Build:  cc -O2 -fopenmp -o elrs_demod elrs_demod.c -lfftw3f -lm
 * Usage:  ./elrs_demod <iq_file> [-s sample_rate_hz] [-f center_freq_hz]
 *                       [-a 0|1] [-u uid0,uid1,uid2,uid3,uid4,uid5]
 *   -a  demod channels the ADC aliases in from outside the band (default 1)
 *   e.g.  ./elrs_demod rec.sigmf-data
 *         ./elrs_demod cap.sc16 -s 61440000 -f 2439900000
 * Output (stdout, time-sorted):
 *   PKT ch<N> t<s> cfo<kHz> snr<preamble> syms:<44 symbols> bits:<220 bits>
 * ELRS_DBG=1 adds per-burst sync details and per-symbol energy/snr on stderr.
 */
#include <stdio.h>
#include <stdlib.h>
#include <limits.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#include <complex.h>
#include <pthread.h>
#include <fftw3.h>                         /* after complex.h: fftwf_complex = float complex */

/* ---- link parameters (333Hz Full = SF5/BW812.5k/CR_LI_4_8/OTA8) ---- */
#ifndef SF
#define SF        5
#endif
#define N         (1<<SF)          /* 32 bins */
#define OS        4                /* oversample at baseband */
#define NSYM      (N*OS)           /* 128 samples/symbol at fs_bb */
#define BW        812500.0
#define FS_BB     (BW*OS)          /* 3.25 MHz baseband */
#ifndef NPAY
#define NPAY      44
#endif               /* data symbols per OTA8 packet (measured:
                                      s0..s43; a half-symbol tail after s43
                                      always repeats s43's bin -> no data) */
#ifndef NPRE
#define NPRE      12               /* preamble up-chirps (250Hz=14, rest=12) */
#endif
#define HOP_INT   4                /* FHSShopInterval */
#define SLOT_S    0.003003         /* packet interval (333Hz) */

/* ---- channelizer ---- */
#define CH_PASS   600e3            /* flat passband half-width (signal 406k + CFO) */
#define CH_STOP   750e3            /* raised-cosine down to 0 here */
#define SEG_S     0.25             /* segment core length */
#define POST_S    0.005            /* look-ahead past the core (> one packet) */

/* ---- FHSS / ISM2G4 domain (fhss.py ISM2G4) ---- */
#define FREQ_START    2400400000LL
#define FREQ_STOP     2479400000LL
#define FREQ_COUNT    80
#define SYNC_CH       (FREQ_COUNT/2)      /* 40 */
#define SEQ_LEN       ((256/FREQ_COUNT)*FREQ_COUNT)  /* 240 */
#define LCG_A         214013u
#define LCG_C         2531011u
#define LCG_M         2147483648u        /* 2^31 */

static long long channel_hz(int ch){
    /* fhss.py channel_hz: freq_start + ch*1MHz (spacing = (stop-start)/(count-1)=1MHz) */
    return FREQ_START + (long long)ch * 1000000LL;
}

/* LCG rng (random.cpp) */
static uint32_t g_seed;
static uint32_t rng(void){ g_seed=(LCG_A*g_seed+LCG_C)%LCG_M; return g_seed>>16; }
static uint32_t rngN(uint32_t m){ return rng()%m; }

/* uid_to_seed (uid.py): seed=(UID2<<24)|(UID3<<16)|(UID4<<8)|(UID5^4), masked 2^31 */
static uint32_t uid_to_seed(const int uid[6]){
    uint32_t s=((uint32_t)uid[2]<<24)|((uint32_t)uid[3]<<16)|((uint32_t)uid[4]<<8)|((uint32_t)(uid[5]^4));
    return s & 0x7FFFFFFFu;
}

/* build_sequence (FHSSrandomiseFHSSsequenceBuild) */
static void build_sequence(uint32_t seed, int *seq){
    g_seed=seed;
    for(int i=0;i<SEQ_LEN;i++){
        int m=i%FREQ_COUNT;
        if(m==0) seq[i]=SYNC_CH;
        else if(m==SYNC_CH) seq[i]=0;
        else seq[i]=m;
    }
    for(int i=0;i<SEQ_LEN;i++){
        if(i%FREQ_COUNT!=0){
            int off=(i/FREQ_COUNT)*FREQ_COUNT;
            int r=rngN(FREQ_COUNT-1)+1;
            int t=seq[i]; seq[i]=seq[off+r]; seq[off+r]=t;
        }
    }
}

/* ---- tiny iterative radix-2 FFT (len power of 2) ---- */
static void fft(double complex *a,int n,int inv){
    for(int i=1,j=0;i<n;i++){
        int bit=n>>1;
        for(;j&bit;bit>>=1) j^=bit;
        j^=bit;
        if(i<j){ double complex t=a[i]; a[i]=a[j]; a[j]=t; }
    }
    for(int len=2;len<=n;len<<=1){
        double ang=2*M_PI/len*(inv?1:-1);
        double complex wl=cos(ang)+I*sin(ang);
        for(int i=0;i<n;i+=len){
            double complex w=1;
            for(int k=0;k<len/2;k++){
                double complex u=a[i+k], v=a[i+k+len/2]*w;
                a[i+k]=u+v; a[i+k+len/2]=u-v; w*=wl;
            }
        }
    }
}

/* base up-chirp (lora.py base_chirp), length NSYM */
static double complex g_upchirp[NSYM];   /* conj of up-chirp = dechirp ref */
static double complex g_dnref[NSYM];      /* conj of down-chirp (for SFD)   */
static void init_chirps(void){
    /* up-chirp: exp(j*2pi*(k^2/(2N) - k/2)/OS-scaled). Match lora.base_chirp(SF,OS,up). */
    for(int k=0;k<NSYM;k++){
        double t=(double)k/OS;             /* sample index in symbol units */
        double ph=2*M_PI*( (t*t)/(2.0*N) - t/2.0 );
        double complex up=cos(ph)+I*sin(ph);
        g_upchirp[k]=conj(up);             /* dechirp with up-ref */
        double phd=-ph;                    /* down-chirp */
        double complex dn=cos(phd)+I*sin(phd);
        g_dnref[k]=conj(dn);
    }
}

/* kth smallest of a[0..n) (0-indexed), Hoare-partition quickselect, O(n);
 * returns exactly the value sort(a)[k] would, so snr is bit-identical to the
 * old full-sort median. Destroys a's order. */
static double quickselect(double *a, int n, int k){
    int lo=0, hi=n-1;
    while(lo<hi){
        double p=a[(lo+hi)/2]; int i=lo, j=hi;
        while(i<=j){ while(a[i]<p)i++; while(a[j]>p)j--;
            if(i<=j){ double t=a[i]; a[i]=a[j]; a[j]=t; i++; j--; } }
        if(k<=j) hi=j; else if(k>=i) lo=i; else break;
    }
    return a[k];
}

/* dechirp one symbol segment (NSYM baseband samples) with ref -> (bin,snr) */
static int dechirp(const double complex *seg, const double complex *ref, double *snr_out){
    double complex buf[NSYM];
    for(int k=0;k<NSYM;k++) buf[k]=seg[k]*ref[k];
    fft(buf,NSYM,0);
    /* fold OS aliases: g[b]=sum_{o} |F[o*N+b]| ... actually reshape(OS,N).sum(0) */
    double g[N]; for(int b=0;b<N;b++) g[b]=0;
    for(int o=0;o<OS;o++) for(int b=0;b<N;b++) g[b]+=cabs(buf[o*N+b]);
    int bb=0; double mx=0; for(int b=0;b<N;b++) if(g[b]>mx){mx=g[b];bb=b;}
    /* median for snr (quickselect = same value as sorting, O(N) not O(N^2)) */
    if(snr_out){
        double tmp[N]; memcpy(tmp,g,sizeof(g));
        double med=quickselect(tmp,N,N/2);
        *snr_out = mx/(med+1e-12);
    }
    return bb;
}

/* dw[j] = bb[j]*exp(-j2pi df j/FS_BB), j<n */
static void derotate(double complex *dw,const double complex *bb,long n,double df){
    double complex ph=1, w=cexp(-I*2*M_PI*df/FS_BB);
    for(long j=0;j<n;j++){ dw[j]=bb[j]*ph; ph*=w; if((j&1023)==1023) ph/=cabs(ph); }
}

/* summed preamble snr over 8 symbols from st, 0 unless all 8 bins agree */
static double pre_q(const double complex *dw,long st,int *bin){
    double q=0; int b0=-1;
    for(int k=0;k<8;k++){ double sn; int bk=dechirp(&dw[st+k*NSYM],g_upchirp,&sn); if(k==0)b0=bk; else if(bk!=b0) return 0; q+=sn; }
    *bin=b0; return q;
}

static int gray_decode(int x){ int m=x; while(x>0){ x>>=1; m^=x; } return m; }

typedef struct { int ch; double t, cfo, snr; int sym[NPAY]; } pkt_t;
typedef struct { pkt_t *v; int n, cap; } pktv_t;
static void pkt_push(pktv_t *a, const pkt_t *p){
    if(a->n==a->cap){ a->cap=a->cap?2*a->cap:64; a->v=realloc(a->v,sizeof(pkt_t)*a->cap); }
    a->v[a->n++]=*p;
}
static int cmp_dbl(const void*a,const void*b){ double x=*(const double*)a,y=*(const double*)b; return (x>y)-(x<y); }
static int pkt_better(const pkt_t*a,const pkt_t*b){
    int va=a->sym[0]==1&&a->sym[1]==1, vb=b->sym[0]==1&&b->sym[1]==1;
    if(va!=vb) return va;
    int ca=fabs(a->cfo)<50e3, cb=fabs(b->cfo)<50e3;
    if(ca!=cb) return ca;
    return a->snr>=b->snr;
}
static int cmp_pkt(const void*a,const void*b){ const pkt_t*x=a,*y=b; return (x->t>y->t)-(x->t<y->t); }

/* overlap-save channelize one channel out of the wideband spectrum blocks
 * `spec` (nblk blocks of L bins) -> baseband `bb` (nbb samples at FS_BB).
 * tb (M), y (ny) are caller scratch. Identical maths for both run modes. */
static void channelize(const fftwf_complex *spec, long nblk, long L, long M, long H, long Hm,
                       double off, double sr, long ny, long nbb, double r,
                       const float *mask, fftwf_plan pi, fftwf_complex *tb,
                       fftwf_complex *y, double complex *bb){
    long k0=lround(off*L/sr);
    for(long j=0;j<nblk;j++){
        const fftwf_complex *sp=spec+j*L;
        for(long m=0;m<M;m++){ long mm=m<M/2?m:m-M, kk=((k0+mm)%L+L)%L; tb[m]=sp[kk]*mask[m]; }
        fftwf_execute_dft(pi,tb,tb);
        double ph=-2*M_PI*(double)k0*(double)(j*H-L/4)/L;
        float complex rot=cos(ph)+I*sin(ph);
        for(long n=0;n<Hm;n++) y[j*Hm+n]=tb[M/4+n]*rot;
    }
    for(long j=0;j<nbb;j++){ double sp=j*r/FS_BB; long i0=(long)sp; double fr=sp-i0;
        bb[j]= (i0+1>=ny)?0 : y[i0]*(1-fr)+y[i0+1]*fr; }
}

/* per-symbol-block energy of one channel's baseband (same grid demod uses) */
static void block_energy(const double complex *bb, long nbb, double *pw){
    long nsym_blk=nbb/NSYM;
    for(long b=0;b<nsym_blk;b++){ double e=0;
        for(int k=0;k<NSYM;k++){ double complex v=bb[b*NSYM+k]; e+=creal(v)*creal(v)+cimag(v)*cimag(v); }
        pw[b]=e; }
}

/* Demodulate every burst in one channel's baseband (FS_BB, centred on the
 * channel). t0 = absolute time of bb[0]. Packets go to out.
 * win (optional, same block grid): the max block energy across all channels.
 * An ELRS single link transmits on one channel at a time, so a burst seen on
 * a channel whose energy is well below the per-block max is in-band leak or an
 * IQ image of the real channel -> reject it before the (expensive) sync
 * instead of demodulating ~15 copies of every burst and dropping all but one
 * in dedup. 0.5x margin keeps any genuine second signal (dedup still guards). */
static void demod_channel(const double complex *bb, long nbb, int ch, double t0, pktv_t *out, const double *win){
    /* energy burst detect (per symbol) */
    long nsym_blk=nbb/NSYM;
    if(nsym_blk<NPRE+NPAY+10) return;
    double *pw=malloc(sizeof(double)*nsym_blk), *tmp=malloc(sizeof(double)*nsym_blk);
    double pmax=0;
    for(long b=0;b<nsym_blk;b++){ double e=0; for(int k=0;k<NSYM;k++){double complex v=bb[b*NSYM+k]; e+=creal(v)*creal(v)+cimag(v)*cimag(v);} pw[b]=tmp[b]=e; if(e>pmax)pmax=e; }
    qsort(tmp,nsym_blk,sizeof(double),cmp_dbl);
    /* noise floor from the 10th percentile, not the median: a fixed-channel
     * TX (WMEAS) is on ~80% of the time, so the median is the signal */
    double thr=tmp[nsym_blk/10]*3.0; free(tmp);
    if(thr<pmax*1e-6) thr=pmax*1e-6;       /* gated recordings: noise floor is exactly 0 */

    /* per-burst sync. In a LoRa preamble (repeated up-chirps) a timing offset
     * of tau chips and a CFO of nu bins are indistinguishable: both move the
     * up-chirp bin, b_up = nu + tau. The SFD down-chirps move the other way,
     * b_dn = nu - tau, so the pair separates them. Searching df wide and
     * taking the best preamble (old code) picked arbitrary (tau,nu) combos
     * and misaligned the data symbols. */
    const long WLEN=NSYM*(NPRE+NPAY+24);
    double complex *dw=malloc(sizeof(double complex)*WLEN);
    long maxblk=nsym_blk-(NPRE+NPAY+10);
    for(long b=0;b<maxblk; ){
        if(pw[b]<thr){ b++; continue; }
        if(win && pw[b]<win[b]*0.5){ b++; continue; }   /* leak/image of another channel */
        long base=b*NSYM-2*NSYM; if(base<0) base=0;
        long wlen=WLEN; if(base+wlen>nbb) wlen=nbb-base;
        /* 1) coarse: the preamble repeats, so any alignment gives one steady
         *    bin -> 4 block-aligned windows, 3 agreeing */
        {
            int bk[4], cnt=0; double sn;
            for(int k=0;k<4;k++){ bk[k]=dechirp(&bb[b*NSYM+k*NSYM],g_upchirp,&sn); if(sn<6) bk[k]=-1-k; }
            for(int k=0;k<4;k++){ int c=0; for(int m=0;m<4;m++) c+=bk[m]==bk[k]; if(c>cnt) cnt=c; }
            if(cnt<3){ b++; continue; }
        }
        long st0=b*NSYM-base;
        /* 2) fractional alignment: df within +-half bin, st at sample step,
         *    maximise summed preamble peak (needs 8 equal bins). Timing and
         *    CFO trade off along a ridge, so scan st alone at df=0 first, then
         *    st +-2 x df +-12.5k around the best.
         *    Seed the st search with ONE dechirp per offset (the preamble peak
         *    snr is sharpest at the clean sub-sample alignment) instead of the
         *    old 8-symbol pre_q at every offset -> 8x fewer FFTs over the sweep.
         *    The refine below still uses the 8-symbol pre_q, so the final
         *    (found, df) and hence the data grid are unchanged. */
        double bestq=0,bestdf=0; long found=-1; int bup=0;
        derotate(dw,bb+base,wlen,0);
        { double seedbest=0; long seedst=st0;
          for(long st=st0; st<st0+NSYM && st+NSYM<wlen; st++){
            double sn; dechirp(&dw[st],g_upchirp,&sn);
            if(sn>seedbest){ seedbest=sn; seedst=st; }
          }
          /* confirm the seed with the real 8-symbol metric; fall back to a
           * full pre_q sweep only if the seed window is not clean (rare,
           * low-SNR) so no burst that the old code synced is dropped */
          int b0=0; double q=pre_q(dw,seedst,&b0);
          if(q>0){ bestq=q; found=seedst; bup=b0; }
          else for(long st=st0; st<st0+NSYM && st+NSYM*8<wlen; st++){
            int bq=0; double qq=pre_q(dw,st,&bq);
            if(qq>bestq){ bestq=qq; found=st; bup=bq; }
          }
        }
        if(found<0){ b++; continue; }
        { double df1=bestdf; long st1=found;
          for(double df=df1-12.5e3; df<=df1+12.5e3; df+=2.5e3){
            derotate(dw,bb+base,wlen,df);
            for(long st=st1-2; st<=st1+2 && st+NSYM*8<wlen; st++){
                if(st<0) continue;
                int b0=0; double q=pre_q(dw,st,&b0);
                if(q>bestq){ bestq=q; bestdf=df; found=st; bup=b0; }
            }
          } }
        derotate(dw,bb+base,wlen,bestdf);
        /* 3) SFD on the preamble grid: two equal-bin down-chirps in a row */
        int bdn=-1; double sbest=0;
        for(int k=4;k<26;k++){
            long p0=found+(long)k*NSYM; if(p0+2*NSYM>wlen) break;
            double s1,s2; int d1=dechirp(&dw[p0],g_dnref,&s1), d2=dechirp(&dw[p0+NSYM],g_dnref,&s2);
            if(d1==d2 && fmin(s1,s2)>sbest){ sbest=fmin(s1,s2); bdn=d1; }
        }
        if(bdn<0||sbest<6){ b++; continue; }
        /* 4) tau,nu from (bup,bdn). 2*tau is known mod N, so tau has two
         *    candidates N/2 apart; the wrong one puts the grid half a symbol
         *    off, which smears the SFD. Keep the one whose SFD is cleaner.
         *    (|nu| alone cannot decide: leak/alias copies sit far off centre.) */
        double d=(double)(((bup-bdn)%N+N)%N), tau=0, nu=0;
        long grid=0; int kd=-1; sbest=0;
        for(int c=0;c<2;c++){
            double tc=d/2-c*N/2.0;
            long gc=found-lround(tc*OS);      /* true symbol boundary */
            while(gc<0) gc+=NSYM;
            /* 5) on this grid: SFD start (two clean down-chirps) */
            for(int k=4;k<26;k++){
                long p0=gc+(long)k*NSYM; if(p0+2*NSYM>wlen) break;
                double s1,s2; dechirp(&dw[p0],g_dnref,&s1); dechirp(&dw[p0+NSYM],g_dnref,&s2);
                if(fmin(s1,s2)>sbest){ sbest=fmin(s1,s2); kd=k; grid=gc; tau=tc; }
            }
        }
        nu=fmod(bup-tau+1.5*N,N)-N/2.0;
        /* odd bup-bdn: half-chip tau leaves nu half a bin off an integer, so
         * the preamble bin rounds either way. Move the residual into df. */
        double nfr=nu-floor(nu);
        if(nfr!=0){
            bestdf+=nfr*BW/N; nu-=nfr;
            derotate(dw,bb+base,wlen,bestdf);
        }
        int hist[N]={0};
        for(int k=0;k<kd-4;k++){ double sn; int bk=dechirp(&dw[grid+k*NSYM],g_upchirp,&sn); if(sn>6) hist[bk]++; }
        int prebin=0; for(int k=1;k<N;k++) if(hist[k]>hist[prebin]) prebin=k;
        long ds=grid+(long)((kd+2.25)*NSYM);
        if(kd<0||ds+NSYM*NPAY>wlen){ b++; continue; }
        pkt_t p; p.ch=ch; p.t=t0+(double)(base+grid)/FS_BB;
        p.cfo=bestdf+(prebin>=N/2?prebin-N:prebin)*BW/N; p.snr=bestq/8;
        for(int s=0;s<NPAY;s++){
            int bn=dechirp(&dw[ds+s*NSYM],g_upchirp,NULL);
            p.sym[s]=((bn-prebin)%N+N)%N;
        }
        pkt_push(out,&p);
        if(getenv("ELRS_DBG")){
            #pragma omp critical(dbg)
            {
            fprintf(stderr,"burst ch%d t%.6fs bup%d bdn%d tau%.1f nu%.1f df%.1fk kd%d prebin%d\n",
                    ch,p.t,bup,bdn,tau,nu,bestdf/1e3,kd,prebin);
            for(int s=-3;s<NPAY+3;s++){ long p0=ds+s*NSYM; if(p0<0||p0+NSYM>wlen) continue;
                double e=0; for(int k=0;k<NSYM;k++) e+=cabs(dw[p0+k])*cabs(dw[p0+k]);
                double su,sd; int bu=dechirp(&dw[p0],g_upchirp,&su); dechirp(&dw[p0],g_dnref,&sd);
                fprintf(stderr,"  s%3d e%10.3g up%2d snr%5.1f dn%5.1f\n",s,e,((bu-prebin)%N+N)%N,su,sd); }
            }
        }
        b=(base+ds+(long)(NPAY*NSYM))/NSYM+1;
    }
    free(dw); free(pw);
}

/* ---- input ---- */
/* pull a number / string value for "key" out of a SigMF meta JSON */
static int meta_num(const char*js,const char*key,double*v){
    const char*p=strstr(js,key); if(!p) return 0;
    p=strchr(p+strlen(key),':'); if(!p) return 0;
    *v=strtod(p+1,NULL); return 1;
}
static int meta_str(const char*js,const char*key,char*v,int n){
    const char*p=strstr(js,key); if(!p) return 0;
    p=strchr(p+strlen(key),':'); if(!p) return 0;
    p=strchr(p,'"'); if(!p) return 0; p++;
    int i=0; while(*p&&*p!='"'&&i<n-1) v[i++]=*p++; v[i]=0; return 1;
}
static int ends_with(const char*s,const char*suf){ size_t a=strlen(s),b=strlen(suf); return a>=b&&!strcmp(s+a-b,suf); }

typedef struct { FILE*f; int cf32, invert, stream, eof; long nsamp;
                 float complex*cache; long csz, cbase, got_last;
                 /* live stream: a reader thread drains the pipe into this ring
                  * so processing stalls never back the FIFO up (bladeRF overrun) */
                 int threaded, rd_done; unsigned char*ring; long ring_cap, wpos, rpos;
                 pthread_t thr; pthread_mutex_t mx; pthread_cond_t cv_data, cv_space; } iqsrc_t;

/* reader thread: pull bps-aligned chunks from the pipe into the ring, blocking
 * only when the ring is full (consumer caught up) */
static void* reader_thread(void*arg){
    iqsrc_t*s=arg; int bps=s->cf32?8:4;
    for(;;){
        pthread_mutex_lock(&s->mx);
        while(s->wpos - s->rpos >= s->ring_cap) pthread_cond_wait(&s->cv_space,&s->mx);
        long woff=s->wpos % s->ring_cap;
        long freeS=(s->ring_cap-(s->wpos-s->rpos))/bps, to_endS=(s->ring_cap-woff)/bps;
        pthread_mutex_unlock(&s->mx);
        long chunkS=freeS; if(chunkS>to_endS)chunkS=to_endS; if(chunkS>65536)chunkS=65536;
        size_t gotS=fread(s->ring+woff,bps,chunkS,s->f);
        pthread_mutex_lock(&s->mx);
        s->wpos += (long)gotS*bps; if(gotS==0) s->rd_done=1;
        pthread_cond_signal(&s->cv_data); pthread_mutex_unlock(&s->mx);
        if(gotS==0) break;
    }
    return NULL;
}
/* consumer: copy `count` samples from the ring into dst (converting), waiting
 * for the reader. The byte->float copy runs outside the lock (the reader never
 * writes into [rpos,wpos), so it is stable), keeping the pipe draining. */
static long ring_pull(iqsrc_t*s, float complex*dst, long count){
    int bps=s->cf32?8:4; long got=0;
    while(got<count){
        pthread_mutex_lock(&s->mx);
        while(s->wpos-s->rpos < bps && !s->rd_done) pthread_cond_wait(&s->cv_data,&s->mx);
        long navail=(s->wpos-s->rpos)/bps, roff=s->rpos%s->ring_cap, to_endS=(s->ring_cap-roff)/bps;
        int done=s->rd_done;
        pthread_mutex_unlock(&s->mx);
        long take=count-got; if(take>navail)take=navail; if(take>to_endS)take=to_endS;
        if(take<=0){ if(done) break; continue; }
        const unsigned char*src=s->ring+roff;
        for(long i=0;i<take;i++){
            float re,im;
            if(s->cf32){ re=((const float*)src)[2*i]; im=((const float*)src)[2*i+1]; }
            else { re=((const int16_t*)src)[2*i]/2048.0f; im=((const int16_t*)src)[2*i+1]/2048.0f; }
            if(s->invert) im=-im;
            dst[got+i]=re+I*im;
        }
        pthread_mutex_lock(&s->mx);
        s->rpos += take*bps; pthread_cond_signal(&s->cv_space); pthread_mutex_unlock(&s->mx);
        got+=take;
    }
    for(long k=got;k<count;k++) dst[k]=0;    /* zero-fill past EOF */
    if(got<count) s->eof=1;
    return got;
}

/* pull one sample at file index j (>=0) from the stream; 0 past EOF */
static inline float complex stream_pull(iqsrc_t*s){
    if(s->eof) return 0;
    unsigned char b[8]; int bps=s->cf32?8:4;
    if(fread(b,bps,1,s->f)<1){ s->eof=1; return 0; }
    float re,im;
    if(s->cf32){ re=((float*)b)[0]; im=((float*)b)[1]; }
    else { re=((int16_t*)b)[0]/2048.0f; im=((int16_t*)b)[1]/2048.0f; }
    if(s->invert) im=-im;
    return re+I*im;
}
/* read n samples from index i0 (may be <0 or past the end -> zeros).
 * stream mode: calls must be monotonic in i0 (the segment loop is); a cache of
 * the last window is shifted forward and only the new tail is pulled from the
 * pipe, so the source is never seeked. */
static void iq_read(iqsrc_t*s,long i0,long n,fftwf_complex*out){
    if(s->stream){
        if(!s->cache){                     /* first window */
            s->csz=n; s->cache=calloc(n,sizeof(float complex)); s->cbase=i0;
            long nneg = i0<0 ? -i0 : 0; if(nneg>n) nneg=n;      /* look-back before data = 0 */
            for(long k=0;k<nneg;k++) s->cache[k]=0;
            if(s->threaded) s->got_last=ring_pull(s,s->cache+nneg,n-nneg);
            else { s->got_last=0; for(long k=nneg;k<n;k++){ float complex v=stream_pull(s); s->cache[k]=v; if(!s->eof) s->got_last++; } }
        } else {
            long d=i0-s->cbase;            /* advance (==C); shift cache, pull tail */
            if(d<0) d=0; if(d>n) d=n;
            memmove(s->cache,s->cache+d,(n-d)*sizeof(float complex));
            if(s->threaded) s->got_last=ring_pull(s,s->cache+(n-d),d);
            else { s->got_last=0; for(long k=n-d;k<n;k++){ float complex v=stream_pull(s); s->cache[k]=v; if(!s->eof) s->got_last++; } }
            s->cbase=i0;
        }
        for(long k=0;k<n;k++) out[k]=s->cache[k];
        return;
    }
    memset(out,0,sizeof(fftwf_complex)*n);
    long a=i0<0?0:i0, e=i0+n>s->nsamp?s->nsamp:i0+n;
    if(e<=a) return;
    int bps=s->cf32?8:4;
    void*buf=malloc((size_t)(e-a)*bps);
    fseek(s->f,a*bps,SEEK_SET);
    size_t got=fread(buf,bps,e-a,s->f);
    for(size_t k=0;k<got;k++){
        float re,im;
        if(s->cf32){ re=((float*)buf)[2*k]; im=((float*)buf)[2*k+1]; }
        else { re=((int16_t*)buf)[2*k]/2048.0f; im=((int16_t*)buf)[2*k+1]/2048.0f; }
        if(s->invert) im=-im;              /* -i: conj input (IQ-inverted link) */
        out[a-i0+k]=re+I*im;
    }
    free(buf);
}

/* sort, drop same-burst duplicates (one burst seen on two channels), print the
 * packets older than cutoff as "PKT ... bits:", and compact the rest back into
 * all (carried to the next flush so cross-segment dups still collapse).
 * cutoff=HUGE_VAL flushes everything (end of a file run). */
static void flush_packets(pktv_t*all,double cutoff,long*nout,long*ndup){
    if(!all->n) return;
    qsort(all->v,all->n,sizeof(pkt_t),cmp_pkt);
    char*drop=calloc(all->n,1);
    for(int i=0;i<all->n;i++) for(int j=i+1;j<all->n && all->v[j].t-all->v[i].t<200e-6;j++){
        if(drop[i]||drop[j]) continue;
        drop[pkt_better(&all->v[i],&all->v[j])?j:i]=1; (*ndup)++;
    }
    int keep=0;
    for(int i=0;i<all->n;i++){
        pkt_t*p=&all->v[i];
        if(p->t>=cutoff){ all->v[keep++]=*p; continue; }   /* too recent: hold */
        if(drop[i]) continue;
        printf("PKT ch%d t%.6f cfo%.1fk snr%.1f syms:",p->ch,p->t,p->cfo/1e3,p->snr);
        for(int s=0;s<NPAY;s++) printf(s?",%d":"%d",p->sym[s]);
        printf(" bits:");
        for(int s=0;s<NPAY;s++){ int g=gray_decode((p->sym[s]+N-1)%N); for(int k=0;k<SF;k++) printf("%d",(g>>k)&1); }
        printf("\n"); (*nout)++;
    }
    fflush(stdout);
    all->n=keep; free(drop);
}

int main(int argc,char**argv){
    if(argc<2){ fprintf(stderr,"usage: %s <iq_file> [-s sr] [-f cf] [-a 0|1] [-u u0,..,u5]\n",argv[0]); return 1; }
    const char*fn=argv[1];
    double sr=0,cf=0; int uid[6], have_uid=0, cf32=ends_with(fn,".cf32"), alias=-1, invert=0;
    for(int i=2;i<argc;i++){
        if(!strcmp(argv[i],"-s")&&i+1<argc) sr=atof(argv[++i]);
        else if(!strcmp(argv[i],"-f")&&i+1<argc) cf=atof(argv[++i]);
        else if(!strcmp(argv[i],"-a")&&i+1<argc) alias=atoi(argv[++i]);
        else if(!strcmp(argv[i],"-i")) invert=1;
        else if(!strcmp(argv[i],"-u")&&i+1<argc){ char*s=strdup(argv[++i]),*p=strtok(s,","); for(int k=0;k<6&&p;k++){uid[k]=atoi(p);p=strtok(NULL,",");} have_uid=1; free(s); }
        else { fprintf(stderr,"unknown arg %s\n",argv[i]); return 1; }
    }
    /* SigMF: accept either half of the pair */
    char datafn[4096], metafn[4096];
    snprintf(datafn,sizeof datafn,"%s",fn); metafn[0]=0;
    if(ends_with(fn,".sigmf-meta")){ snprintf(metafn,sizeof metafn,"%s",fn); strcpy(datafn+strlen(datafn)-4,"data"); }
    else if(ends_with(fn,".sigmf-data")){ snprintf(metafn,sizeof metafn,"%s",fn); strcpy(metafn+strlen(metafn)-4,"meta"); }
    if(metafn[0]){
        FILE*m=fopen(metafn,"rb");
        if(m){
            char js[65536]; size_t n=fread(js,1,sizeof js-1,m); js[n]=0; fclose(m);
            double v; char dt[64];
            if(sr==0&&meta_num(js,"\"core:sample_rate\"",&v)) sr=v;
            if(cf==0&&meta_num(js,"\"core:frequency\"",&v)) cf=v;
            if(meta_str(js,"\"core:datatype\"",dt,sizeof dt)){
                if(!strncmp(dt,"cf32",4)) cf32=1;
                else if(!strncmp(dt,"ci16",4)) cf32=0;
                else { fprintf(stderr,"unsupported SigMF datatype %s\n",dt); return 1; }
            }
        } else fprintf(stderr,"warning: no meta %s\n",metafn);
    }
    if(sr<=0||cf<=0){ fprintf(stderr,"sample rate / centre frequency unknown: give -s and -f\n"); return 1; }

    init_chirps();
    if(have_uid){
        int seq[SEQ_LEN];
        build_sequence(uid_to_seed(uid),seq);
        fprintf(stderr,"UID seed=%u seq[0..9]=",uid_to_seed(uid));
        for(int i=0;i<10;i++) fprintf(stderr,"%d ",seq[i]);
        fprintf(stderr,"\n");
    }

    iqsrc_t src={0}; src.cf32=cf32; src.invert=invert;
    src.stream = !strcmp(datafn,"-");      /* "-" = read IQ from stdin, no recording */
    if(src.stream){
        src.f=stdin; src.nsamp=LONG_MAX;
        int bps=cf32?8:4;
        long rb=(long)(6.0*sr)*bps; if(rb>512L*1024*1024) rb=512L*1024*1024; rb-=rb%bps;
        src.threaded=1; src.ring_cap=rb; src.ring=malloc(rb); src.wpos=src.rpos=0; src.rd_done=0;
        pthread_mutex_init(&src.mx,NULL); pthread_cond_init(&src.cv_data,NULL); pthread_cond_init(&src.cv_space,NULL);
        pthread_create(&src.thr,NULL,reader_thread,&src);
        fprintf(stderr,"stdin stream @ %.0f Hz, cf %.4f MHz, %s (live, %ld MB ring reader)\n",sr,cf/1e6,cf32?"cf32":"ci16",rb>>20);
    } else {
        src.f=fopen(datafn,"rb");
        if(!src.f){ perror(datafn); return 1; }
        fseek(src.f,0,SEEK_END); src.nsamp=ftell(src.f)/(cf32?8:4);
        fprintf(stderr,"%s: %ld samples, %.3f s @ %.0f Hz, cf %.4f MHz, %s\n",
                datafn,src.nsamp,src.nsamp/sr,sr,cf/1e6,cf32?"cf32":"ci16");
    }

    /* ---- channelizer: FFT overlap-save filter bank ----
     * Forward FFT of L wideband samples per block (hop L/2). For each channel
     * take the M bins around it, apply the mask, inverse FFT of size M and
     * keep the middle half -> that channel's signal, low-passed and
     * decimated to r = sr*M/L. Then linear-interp r -> FS_BB. */
    long L=1; while(L<sr*0.002) L<<=1; if(L<1024) L=1024;
    long M=1; while(M<L && sr*M/L<2.4e6) M<<=1;
    double r=sr*M/L;
    long H=L/2, Hm=M/2;
    /* Channels inside the band, plus (alias on, default) channels folded in
     * from outside it. Measured: raw 61.44 MSPS bladeRF captures show ch79 at
     * ch18-440k, ch1 at ch62+440k, ... with ~normal SNR, and ch9/ch70
     * straddle Nyquist; BEWE SigMF recordings fold too (2.5 MSPS at
     * 2439.98: ch41 lands 500k below ch39). Complex sampling is periodic in
     * sr, so the mod-L bin pick below recovers them; report the real channel. */
    if(alias<0) alias=1;
    int chs[FREQ_COUNT], nch=0, nal=0; double offs[FREQ_COUNT];
    double half=sr/2-BW/2;                 /* whole signal below Nyquist */
    if(BW/2 > fmin(sr,r)/2){ fprintf(stderr,"sample rate too low for %.0f Hz LoRa\n",BW); return 1; }
    for(int ch=0;ch<FREQ_COUNT;ch++){
        double off=channel_hz(ch)-cf;
        if(fabs(off)>half){
            if(!alias||fabs(off)>=sr) continue;
            if(fabs(off)>sr/2){ off+= off>0?-sr:sr; nal++; }
        }
        chs[nch]=ch; offs[nch++]=off;
    }
    if(!nch){ fprintf(stderr,"no ELRS channel inside the captured band\n"); return 1; }
    fprintf(stderr,"FFT L=%ld M=%ld -> %.0f Hz per channel, %d channels (%d aliased from outside the band)\n",L,M,r,nch,nal);
    float *mask=malloc(sizeof(float)*M);
    for(long m=0;m<M;m++){
        long mm=m<M/2?m:m-M; double f=fabs(mm*sr/L);
        mask[m]= f<=CH_PASS?1.0f : f>=CH_STOP?0.0f : (float)(0.5*(1+cos(M_PI*(f-CH_PASS)/(CH_STOP-CH_PASS))));
        mask[m]/=L;                         /* FFTW is unnormalised */
    }

    long C=((long)(SEG_S*sr)/H+1)*H;        /* segment core, whole blocks */
    long P=H;                               /* look-back (partial preamble) */
    long Q=((long)(POST_S*sr)/H+1)*H;       /* look-ahead */
    long K=P+C+Q, nblk=K/H;
    fftwf_complex *xin=fftwf_malloc(sizeof(fftwf_complex)*(K+H));
    fftwf_complex *spec=fftwf_malloc(sizeof(fftwf_complex)*L*nblk);
    fftwf_plan pf=fftwf_plan_dft_1d(L,xin,spec,FFTW_FORWARD,FFTW_ESTIMATE);
    fftwf_complex *tb=fftwf_malloc(sizeof(fftwf_complex)*M);
    fftwf_plan pi=fftwf_plan_dft_1d(M,tb,tb,FFTW_BACKWARD,FFTW_ESTIMATE);
    fftwf_free(tb);

    pktv_t all={0}; long nout=0, ndup=0;
    long ny=nblk*Hm, nbb=(long)(ny*FS_BB/r);
    long nsym_blk=nbb/NSYM;                  /* blocks per segment (energy grid) */
    if(!src.stream){
        /* FILE MODE: segments are independent (random-access read), so run them
         * across all cores. Each thread keeps its own file handle, FFT scratch
         * and channel buffers; FFTW plan execute_dft is thread-safe on distinct
         * arrays. Packets collected, deduped and printed once at the end. */
        long nseg=(src.nsamp+C-1)/C; long done=0;
        #pragma omp parallel
        {
            iqsrc_t s2=src; s2.f=fopen(datafn,"rb");
            fftwf_complex *xin2=fftwf_malloc(sizeof(fftwf_complex)*(K+H));
            fftwf_complex *spec2=fftwf_malloc(sizeof(fftwf_complex)*L*nblk);
            fftwf_complex *tb=fftwf_malloc(sizeof(fftwf_complex)*M);
            fftwf_complex *y=fftwf_malloc(sizeof(fftwf_complex)*ny);
            double complex *bb=malloc(sizeof(double complex)*nbb);
            double *E=malloc(sizeof(double)*nch*nsym_blk), *win=malloc(sizeof(double)*nsym_blk);
            pktv_t loc={0};
            #pragma omp for schedule(dynamic)
            for(long seg=0;seg<nseg;seg++){
                long s0=seg*C;
                iq_read(&s2,s0-P-L/4,K+H,xin2);
                for(long j=0;j<nblk;j++) fftwf_execute_dft(pf,xin2+j*H,spec2+j*L);
                /* pass A: per-channel block energy -> per-block max (winner) */
                for(int ci=0;ci<nch;ci++){
                    channelize(spec2,nblk,L,M,H,Hm,offs[ci],sr,ny,nbb,r,mask,pi,tb,y,bb);
                    block_energy(bb,nbb,E+(long)ci*nsym_blk);
                }
                for(long b=0;b<nsym_blk;b++){ double mx=0; for(int ci=0;ci<nch;ci++){ double e=E[(long)ci*nsym_blk+b]; if(e>mx)mx=e; } win[b]=mx; }
                /* pass B: demod only bursts on the strongest channel per block */
                for(int ci=0;ci<nch;ci++){
                    channelize(spec2,nblk,L,M,H,Hm,offs[ci],sr,ny,nbb,r,mask,pi,tb,y,bb);
                    pktv_t cp={0};
                    demod_channel(bb,nbb,chs[ci],(double)(s0-P)/sr,&cp,win);
                    for(int k=0;k<cp.n;k++){ double ti=cp.v[k].t*sr; if(ti>=s0 && ti<s0+C) pkt_push(&loc,&cp.v[k]); }
                    free(cp.v);
                }
                #pragma omp atomic
                done++;
                if((seg&7)==0) fprintf(stderr,"\r%ld / %ld segments",done,nseg);
            }
            #pragma omp critical(merge)
            for(int k=0;k<loc.n;k++) pkt_push(&all,&loc.v[k]);
            free(loc.v); free(bb); free(E); free(win); fftwf_free(y); fftwf_free(tb);
            fftwf_free(xin2); fftwf_free(spec2); if(s2.f) fclose(s2.f);
        }
    } else {
        /* STREAM MODE: the pipe is sequential, but for heavy SF (SF7/8) the
         * per-segment demod does not keep up on the few channels a narrowband
         * live capture holds (dedup leaves one busy channel -> one busy core).
         * So read a batch of NBATCH segments at once (still one monotonic pass
         * over the pipe, the look-back/ahead overlap carried in the cache) and
         * run the segments across all cores exactly like file mode; each thread
         * owns a whole segment (energy winner + demod), so no shared state.
         * Bits appear ~one batch behind the RF. */
        long NBATCH=(long)(1e9/(8.0*C)); if(NBATCH>16)NBATCH=16; if(NBATCH<2)NBATCH=2;
        long span=(NBATCH-1)*C + K + H;
        fftwf_complex *xbuf=fftwf_malloc(sizeof(fftwf_complex)*span);
        for(long bs=0; ; bs+=NBATCH*C){
            iq_read(&src,bs-P-L/4,span,xbuf);
            if(src.eof && src.got_last==0) break;
            #pragma omp parallel
            {
                fftwf_complex *spec2=fftwf_malloc(sizeof(fftwf_complex)*L*nblk);
                fftwf_complex *tb=fftwf_malloc(sizeof(fftwf_complex)*M);
                fftwf_complex *y=fftwf_malloc(sizeof(fftwf_complex)*ny);
                double complex *bb=malloc(sizeof(double complex)*nbb);
                double *E=malloc(sizeof(double)*nch*nsym_blk), *win=malloc(sizeof(double)*nsym_blk);
                pktv_t loc={0};
                #pragma omp for schedule(dynamic)
                for(long sg=0; sg<NBATCH; sg++){
                    long s0=bs+sg*C;
                    fftwf_complex *xw=xbuf+sg*C;      /* this segment's window */
                    for(long j=0;j<nblk;j++) fftwf_execute_dft(pf,xw+j*H,spec2+j*L);
                    /* pass A: per-channel block energy -> per-block winner */
                    for(int ci=0;ci<nch;ci++){
                        channelize(spec2,nblk,L,M,H,Hm,offs[ci],sr,ny,nbb,r,mask,pi,tb,y,bb);
                        block_energy(bb,nbb,E+(long)ci*nsym_blk);
                    }
                    for(long b=0;b<nsym_blk;b++){ double mx=0; for(int ci=0;ci<nch;ci++){ double e=E[(long)ci*nsym_blk+b]; if(e>mx)mx=e; } win[b]=mx; }
                    /* pass B: demod only the strongest channel per block */
                    for(int ci=0;ci<nch;ci++){
                        channelize(spec2,nblk,L,M,H,Hm,offs[ci],sr,ny,nbb,r,mask,pi,tb,y,bb);
                        pktv_t cp={0};
                        demod_channel(bb,nbb,chs[ci],(double)(s0-P)/sr,&cp,win);
                        for(int k=0;k<cp.n;k++){ double ti=cp.v[k].t*sr; if(ti>=s0 && ti<s0+C) pkt_push(&loc,&cp.v[k]); }
                        free(cp.v);
                    }
                }
                #pragma omp critical(merge)
                for(int k=0;k<loc.n;k++) pkt_push(&all,&loc.v[k]);
                free(loc.v); free(bb); free(E); free(win); fftwf_free(y); fftwf_free(tb); fftwf_free(spec2);
            }
            flush_packets(&all,(double)(bs+NBATCH*C)/sr-1e-3,&nout,&ndup);
            fprintf(stderr,"\r%.1f s in, %ld packets",(double)(bs+NBATCH*C)/sr,nout);
            if(src.eof) break;
        }
        fftwf_free(xbuf);
    }
    flush_packets(&all,HUGE_VAL,&nout,&ndup);          /* final: everything held */
    fprintf(stderr,"\n");
    fprintf(stderr,"demoded %ld packets (%d bits each, pre-CR_LI-map), %ld same-burst duplicates dropped\n",nout,NPAY*SF,ndup);
    fftwf_destroy_plan(pf); fftwf_destroy_plan(pi);
    fftwf_free(xin); fftwf_free(spec); free(mask); free(all.v);
    if(src.threaded){ pthread_join(src.thr,NULL); free(src.ring);
        pthread_mutex_destroy(&src.mx); pthread_cond_destroy(&src.cv_data); pthread_cond_destroy(&src.cv_space); }
    if(!src.stream) fclose(src.f); free(src.cache);
    return 0;
}
