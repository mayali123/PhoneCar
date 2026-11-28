"""Sensor timing precision regression tests; physical serial devices are unused."""
import pytest
from nav_msgs.msg import Odometry
from leap_serial_bridge.conversion import stamp, odom_transform

@pytest.mark.parametrize('ns',[-1,0,1,99,100,101,999999999,1000000001,1795012825940122334])
def test_sensor_stamps_exactly_fit_cartographer_ticks(ns):
    t=stamp(ns)
    represented=t.sec*10**9+t.nanosec
    assert represented%100==0
    assert 0 <= ns-represented < 100
    assert 0 <= t.nanosec < 10**9

def test_sensor_time_order_and_derived_tf_share_exact_stamp():
    source=[999999991,1000000991,1000020991]
    previous=None
    for ns in source:
        odom=Odometry()
        odom.header.stamp=stamp(ns)
        tf=odom_transform(odom)
        assert tf.header.stamp==odom.header.stamp
        represented=tf.header.stamp.sec*10**9+tf.header.stamp.nanosec
        if previous is not None:
            assert represented>previous
        previous=represented
