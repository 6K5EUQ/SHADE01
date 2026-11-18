#!/usr/bin/env python3
"""central 공유기에 UDP 포트 하나를 UPnP 로 연다 — Tailscale 피어 릴레이용 (2026-11-18).

    python3 upnp_map.py 40000 192.168.201.200 add   # 연다 (기한 없음)
    python3 upnp_map.py 40000 192.168.201.200 get   # 확인
    python3 upnp_map.py 40000 192.168.201.200 delete   # 지운다

표준 라이브러리만. 공유기를 껐다 켜면 UPnP 매핑이 사라질 수 있어 central cron 이 30분마다 다시 연다.
"""
import socket, re, urllib.request, sys
PORT=int(sys.argv[1]); IP=sys.argv[2]; ACTION=sys.argv[3] if len(sys.argv)>3 else 'add'
msg=('M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n').encode()
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.settimeout(3); s.sendto(msg,('239.255.255.250',1900))
loc=None
try:
    while True:
        d,a=s.recvfrom(4096); m=re.search(rb'(?i)location:\s*(\S+)',d)
        if m: loc=m.group(1).decode(); break
except socket.timeout: pass
if not loc: sys.exit('IGD 없음')
x=urllib.request.urlopen(loc,timeout=5).read().decode()
base=re.match(r'(https?://[^/]+)',loc).group(1)
for st in ('WANIPConnection:2','WANIPConnection:1','WANPPPConnection:1'):
    m=re.search(r'<serviceType>(urn:schemas-upnp-org:service:%s)</serviceType>.*?<controlURL>([^<]+)</controlURL>'%st,x,re.S)
    if m: svc,ctl=m.group(1),m.group(2); break
else: sys.exit('WAN 서비스 없음')
url=ctl if ctl.startswith('http') else base+('' if ctl.startswith('/') else '/')+ctl
if ACTION=='add':
    body=('<NewRemoteHost></NewRemoteHost><NewExternalPort>%d</NewExternalPort><NewProtocol>UDP</NewProtocol>'
          '<NewInternalPort>%d</NewInternalPort><NewInternalClient>%s</NewInternalClient><NewEnabled>1</NewEnabled>'
          '<NewPortMappingDescription>shade01-tailscale-peer-relay</NewPortMappingDescription><NewLeaseDuration>0</NewLeaseDuration>')%(PORT,PORT,IP)
    act='AddPortMapping'
else:
    body='<NewRemoteHost></NewRemoteHost><NewExternalPort>%d</NewExternalPort><NewProtocol>UDP</NewProtocol>'%PORT
    act='DeletePortMapping' if ACTION=='delete' else 'GetSpecificPortMappingEntry'
env=('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
     '<s:Body><u:%s xmlns:u="%s">%s</u:%s></s:Body></s:Envelope>')%(act,svc,body,act)
req=urllib.request.Request(url,data=env.encode(),headers={'Content-Type':'text/xml; charset="utf-8"','SOAPAction':'"%s#%s"'%(svc,act)})
try:
    r=urllib.request.urlopen(req,timeout=5).read().decode(); print(act,'OK', re.sub(r'<[^>]+>',' ',r).split()[-6:])
except urllib.error.HTTPError as e:
    print(act,'FAIL',e.code, re.sub(r'<[^>]+>',' ',e.read().decode()).split()[-4:])
