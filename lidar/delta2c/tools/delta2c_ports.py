"""Select a user-specified port, or the single enumerated USB serial port."""
import glob


def resolve_port(value):
    if value != 'auto':
        return value
    ports = sorted(set(glob.glob('/dev/ttyUSB*')+glob.glob('/dev/ttyACM*')))
    if len(ports) != 1:
        raise ValueError('auto requires exactly one USB serial port; found '+str(ports)+'. Set --port explicitly.')
    return ports[0]
