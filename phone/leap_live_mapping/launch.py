"""Live mapping with the previously validated LEAP configuration; no motion publisher."""
from pathlib import Path
import os
from launch import LaunchDescription
from launch.actions import ExecuteProcess, RegisterEventHandler, EmitEvent
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch_ros.actions import Node


def generate_launch_description():
    run = Path(os.environ['LEAP_MAPPING_RUN'])
    cartographer = Node(
        package='cartographer_ros', executable='cartographer_node',
        name='leap_live_cartographer', output='screen',
        arguments=['-configuration_directory', str(run),
                   '-configuration_basename', 'config.lua',
                   '-save_state_filename', str(run / 'shutdown.pbstream')],
        parameters=[{'use_sim_time': False}],
        remappings=[('scan', '/scan'), ('imu', '/imu'), ('odom', '/leap_mapping/odom')])
    odom_guard = ExecuteProcess(cmd=['python3', str(Path(__file__).resolve().parent / 'odom_guard.py')], output='screen')
    actions = [
        odom_guard,
        RegisterEventHandler(OnProcessExit(
            target_action=odom_guard,
            on_exit=[EmitEvent(event=Shutdown(reason='SLAM odometry guard exited'))])),
        RegisterEventHandler(OnProcessExit(
            target_action=cartographer,
            on_exit=[EmitEvent(event=Shutdown(reason='Cartographer exited'))])),
        Node(package='robot_state_publisher', executable='robot_state_publisher',
             name='leap_mapping_sensor_frames',
             parameters=[{'robot_description': (run / 'sensors.urdf').read_text(),
                          'use_sim_time': False}],
             remappings=[('joint_states', '/leap_mapping_unused_joint_states')]),
        cartographer,
        Node(package='cartographer_ros', executable='cartographer_occupancy_grid_node',
             name='leap_live_occupancy_grid', output='screen',
             arguments=['-resolution', '0.05', '-publish_period_sec', '1.0'],
             parameters=[{'use_sim_time': False}]),
    ]
    if os.environ.get('LEAP_MAPPING_RECORD', '0') == '1':
        actions.append(ExecuteProcess(cmd=['ros2', 'bag', 'record', '-o', str(run / 'bag'),
                            '/scan', '/imu', '/odom', '/tf', '/tf_static'],
                       output='screen'))
    return LaunchDescription(actions)
