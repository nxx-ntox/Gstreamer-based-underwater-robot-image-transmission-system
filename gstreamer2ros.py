#!/usr/bin/env python3
import rospy
import socket
import threading
import numpy as np
import gi

from sensor_msgs.msg import Image, Imu, Range
from geometry_msgs.msg import TwistStamped
from cv_bridge import CvBridge

gi.require_version('Gst', '1.0')
gi.require_version('GstApp', '1.0')
from gi.repository import Gst, GstApp

# --- 配置区域 ---
LISTEN_IP = "0.0.0.0" # 监听所有网卡
PORTS = {
    # 视频端口
    'cam1': 5600,    # 来自 ros2gstreamer 的摄像头1
    'cam2': 5601,    # 来自 ros2gstreamer 的摄像头2
    'fc_cam': 5602,  # 飞控舱视频流 (请确保飞控推流到此端口)

    # 数据端口
    'imu': 5603,     # 摄像头 IMU
    'dvl_imu': 5604, # DVL 7轴 IMU
    'dvl_vel': 5605, # DVL 速度
    'dvl_rng': 5606  # DVL 海底距离
}
# ----------------

class VideoReceiver:
    """接收 UDP H264 视频流并发布为 ROS Image 话题"""
    def __init__(self, port, topic_name, frame_id="world"):
        self.topic_name = topic_name
        self.frame_id = frame_id
        self.pub = rospy.Publisher(topic_name, Image, queue_size=10)
        self.bridge = CvBridge()

        # GStreamer 接收管线 (含 NVIDIA 硬件解码，如无 N 卡请去掉 nvvidconv)
        # 如果在非 NVIDIA 平台上运行，请将 'nvvidconv !' 删除，并可能需要将 'decodebin' 改为 'avdec_h264'
        self.pipeline_str = (
            f"udpsrc port={port} ! application/x-rtp, media=(string)video, clock-rate=(int)90000, encoding-name=(string)H264 ! "
            "rtph264depay ! h264parse ! decodebin ! "
            "nvvidconv ! videoconvert ! video/x-raw, format=BGR ! "
            "appsink name=sink emit-signals=true sync=false max-buffers=1 drop=true"
        )
        
        try:
            self.pipeline = Gst.parse_launch(self.pipeline_str)
            self.sink = self.pipeline.get_by_name('sink')
            self.sink.connect('new-sample', self.on_new_sample)
            self.pipeline.set_state(Gst.State.PLAYING)
            rospy.loginfo(f"Video Bridge 启动: 端口 {port} -> 话题 {topic_name}")
        except Exception as e:
            rospy.logerr(f"Video Bridge (端口 {port}) 启动失败: {e}")

    def on_new_sample(self, sink):
        sample = sink.emit('pull-sample')
        buf = sample.get_buffer()
        caps = sample.get_caps()
        h = caps.get_structure(0).get_value('height')
        w = caps.get_structure(0).get_value('width')
        arr = np.ndarray((h, w, 3), buffer=buf.extract_dup(0, buf.get_size()), dtype=np.uint8)
        
        img_msg = self.bridge.cv2_to_imgmsg(arr, "bgr8")
        img_msg.header.stamp = rospy.Time.now()
        img_msg.header.frame_id = self.frame_id
        self.pub.publish(img_msg)
        return Gst.FlowReturn.OK

    def stop(self):
        self.pipeline.set_state(Gst.State.NULL)

class UdpDataReceiver(threading.Thread):
    """接收 UDP 字符串数据并解析发布为指定 ROS 话题"""
    def __init__(self, port, topic_name, msg_type, parse_func):
        super().__init__()
        self.port = port
        self.topic_name = topic_name
        self.pub = rospy.Publisher(topic_name, msg_type, queue_size=10)
        self.parse_func = parse_func
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((LISTEN_IP, self.port))
        self.running = True
        self.daemon = True # 设置为守护线程，随主程序退出
        self.start()
        rospy.loginfo(f"Data Bridge 启动: 端口 {port} -> 话题 {topic_name}")

    def run(self):
        while self.running and not rospy.is_shutdown():
            try:
                self.sock.settimeout(1.0)
                data, _ = self.sock.recvfrom(1024)
                msg = self.parse_func(data.decode('utf-8').strip())
                if msg:
                    self.pub.publish(msg)
            except socket.timeout:
                continue
            except Exception as e:
                # rospy.logwarn_throttle(1.0, f"数据解析错误 ({self.topic_name}): {e}")
                pass
        self.sock.close()

    def stop(self):
        self.running = False

# --- 数据解析回调函数 ---
def parse_imu(data_str, frame_id="imu_link"):
    try:
        # 格式: qx,qy,qz,qw
        parts = [float(x) for x in data_str.split(',')]
        if len(parts) < 4: return None
        msg = Imu()
        msg.header.stamp = rospy.Time.now()
        msg.header.frame_id = frame_id
        msg.orientation.x, msg.orientation.y, msg.orientation.z, msg.orientation.w = parts[:4]
        # 可选：如果数据包含角速度/加速度，继续解析 parts[4:]
        msg.orientation_covariance[0] = -1 # 表示无协方差数据
        return msg
    except: return None

def parse_twist(data_str, frame_id="dvl_link"):
    try:
        # 格式: vx,vy,vz
        parts = [float(x) for x in data_str.split(',')]
        if len(parts) < 3: return None
        msg = TwistStamped()
        msg.header.stamp = rospy.Time.now()
        msg.header.frame_id = frame_id
        msg.twist.linear.x, msg.twist.linear.y, msg.twist.linear.z = parts[:3]
        return msg
    except: return None

def parse_range(data_str, frame_id="dvl_sonar_link"):
    try:
        # 格式: range_value
        val = float(data_str)
        msg = Range()
        msg.header.stamp = rospy.Time.now()
        msg.header.frame_id = frame_id
        msg.radiation_type = Range.ULTRASOUND
        msg.field_of_view = 0.1  # 根据 DVL 实际参数修改
        msg.min_range = 0.1      # 根据 DVL 实际参数修改
        msg.max_range = 100.0    # 根据 DVL 实际参数修改
        msg.range = val
        return msg
    except: return None

def main():
    Gst.init(None)
    rospy.init_node('pc_udp_bridge', anonymous=True)

    # --- 1. 启动 3 路视频接收 ---
    cam1 = VideoReceiver(PORTS['cam1'], '/pc/cam1/image_raw', 'cam1_link')
    cam2 = VideoReceiver(PORTS['cam2'], '/pc/cam2/image_raw', 'cam2_link')
    fc_cam = VideoReceiver(PORTS['fc_cam'], '/pc/fc_cam/image_raw', 'fc_cam_link')

    # --- 2. 启动 4 路数据接收 ---
    # 使用 lambda 表达式传递不同的 frame_id
    imu_rx = UdpDataReceiver(PORTS['imu'], '/pc/imu', Imu, 
                             lambda d: parse_imu(d, 'oak_imu_link'))
    
    dvl_imu_rx = UdpDataReceiver(PORTS['dvl_imu'], '/pc/dvl/imu', Imu, 
                                 lambda d: parse_imu(d, 'dvl_link'))
    
    dvl_vel_rx = UdpDataReceiver(PORTS['dvl_vel'], '/pc/dvl/velocity', TwistStamped, 
                                 lambda d: parse_twist(d, 'dvl_link'))
    
    dvl_rng_rx = UdpDataReceiver(PORTS['dvl_rng'], '/pc/dvl/range', Range, 
                                 lambda d: parse_range(d, 'dvl_link'))

    rospy.loginfo("所有桥接已启动，开始监听...")
    rospy.spin()

    # 停止视频管线 (数据线程是 daemon，会自动停止)
    cam1.stop()
    cam2.stop()
    fc_cam.stop()

if __name__ == '__main__':
    main()