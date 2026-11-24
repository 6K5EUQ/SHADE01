"""Pull the topics the sim check needs out of a .ulg into a cached .npz (one per log).

    .venv/bin/python tools/simcheck/extract.py logs/log_698_*.ulg ...

Times are seconds from the first input_rc sample. The FC parameters the flight ran with
(the log's own initial parameters) go in as `params` (JSON).
"""
import sys, os, json, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'qgclog'))
warnings.filterwarnings('ignore')
import numpy as np
import qgclog
qgclog._patch_pyulog()
from pyulog import ULog

CACHE = Path(os.environ.get('SIMCHECK_CACHE', Path.home() / '.cache' / 'shade01-simcheck'))
TOPICS = {
    'input_rc': ['values[%d]' % i for i in range(16)],
    'manual_control_setpoint': ['roll', 'pitch', 'yaw', 'throttle', 'valid'],
    'vehicle_local_position': ['x', 'y', 'z', 'vx', 'vy', 'vz', 'ax', 'ay', 'az', 'heading', 'dist_bottom'],
    'vehicle_attitude': ['q[0]', 'q[1]', 'q[2]', 'q[3]'],
    'vehicle_attitude_setpoint': ['q_d[0]', 'q_d[1]', 'q_d[2]', 'q_d[3]', 'thrust_body[0]', 'thrust_body[2]'],
    'trajectory_setpoint': ['position[0]', 'position[1]', 'position[2]', 'velocity[0]', 'velocity[1]', 'velocity[2]', 'acceleration[0]', 'acceleration[1]', 'acceleration[2]', 'yaw'],
    'vehicle_local_position_setpoint': ['x', 'y', 'z', 'vx', 'vy', 'vz', 'acceleration[0]', 'acceleration[1]', 'acceleration[2]'],
    'vehicle_status': ['nav_state', 'arming_state', 'vehicle_type', 'in_transition_mode', 'in_transition_to_fw'],
    'vtol_vehicle_status': ['vehicle_vtol_state'],
    'vehicle_land_detected': ['landed', 'maybe_landed', 'ground_contact'],
    'wind': ['windspeed_north', 'windspeed_east'],
    'airspeed_validated': ['indicated_airspeed_m_s', 'calibrated_airspeed_m_s', 'true_airspeed_m_s', 'airspeed_source', 'calibrated_ground_minus_wind_m_s'],
    'airspeed': ['indicated_airspeed_m_s', 'air_temperature_celsius'],
    'battery_status': ['voltage_v', 'current_a', 'discharged_mah', 'remaining'],
    'actuator_motors': ['control[%d]' % i for i in range(5)],
    'actuator_servos': ['control[%d]' % i for i in range(5)],
    'tecs_status': ['altitude_sp', 'altitude_reference', 'height_rate_setpoint', 'height_rate', 'equivalent_airspeed_sp', 'true_airspeed_sp', 'true_airspeed_filtered', 'pitch_sp_rad', 'throttle_sp', 'throttle_trim', 'pitch_integ', 'throttle_integ'],
    'fixed_wing_lateral_setpoint': ['lateral_acceleration', 'course', 'airspeed_direction'],
    'vehicle_global_position': ['lat', 'lon', 'alt'],
    'navigator_mission_item': ['instance_count', 'sequence_current', 'nav_cmd', 'latitude', 'longitude', 'altitude', 'acceptance_radius', 'time_inside', 'loiter_radius', 'altitude_is_relative'],
    'home_position': ['lat', 'lon', 'alt', 'x', 'y', 'z'],
}


def extract(path, force=False):
    path = Path(path)
    out = CACHE / (path.stem + '.npz')
    if out.exists() and not force and out.stat().st_mtime >= path.stat().st_mtime:
        return out
    CACHE.mkdir(parents=True, exist_ok=True)
    u = ULog(str(path), list(TOPICS))
    data = {}
    t0 = None
    for d in u.data_list:
        if d.name == 'input_rc' and d.multi_id == 0:
            t0 = int(d.data['timestamp'][0])
    if t0 is None:
        raise RuntimeError('no input_rc')
    for d in u.data_list:
        if d.multi_id != 0 or d.name not in TOPICS:
            continue
        ts = d.data['timestamp'].astype(np.int64)
        data[d.name + '/t'] = (ts - t0) / 1e6
        for f in TOPICS[d.name]:
            if f in d.data:
                data[d.name + '/' + f] = d.data[f].astype(np.float64)
    data['params'] = np.array(json.dumps(u.initial_parameters))
    data['t0_us'] = np.array(t0)
    data['start_utc'] = np.array(u.start_timestamp)
    np.savez_compressed(out, **data)
    return out


def load(path):
    out = extract(path)
    z = np.load(out, allow_pickle=False)
    D = {k: z[k] for k in z.files}
    D['params'] = json.loads(str(D['params']))
    return D


def _one(p):
    try:
        extract(p)
        return p, None
    except Exception as e:  # report and keep going
        return p, repr(e)


if __name__ == '__main__':
    import multiprocessing as mp
    with mp.Pool() as pool:
        for p, err in pool.imap_unordered(_one, sys.argv[1:]):
            print(('FAIL ' + err + ' ') if err else 'ok   ', p)
