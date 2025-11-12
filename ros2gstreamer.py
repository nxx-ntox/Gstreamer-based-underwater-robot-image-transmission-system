#!/usr/bin/env python3
import sys
import gi
import rospy
import cv2
import socket
# 导入需要的 ROS 消息类型
from sensor_msgs.msg import Image, Imu, Range
from geometry_msgs.msg import TwistStamped
from cv_bridge import CvBridge

# 导入GStreamer库
gi.require_version('Gst', '1.0')
from gi.repository import Gst

# =========================================
# significant: ip
TARGET_IP = "192.168.1.110" 
# =========================================

#cam1
CAM_C_TOPIC = "/oak_ffc_sync_publisher/CAM_C/image"
CAM_C_PORT = 5600
CAM_C_WIDTH = 1920
CAM_C_HEIGHT = 1200
CAM_C_FPS = 30

#cam2
CAM_2_TOPIC = "/cameras/downward/image_raw" 
CAM_2_PORT = 5601 
CAM_2_WIDTH = 640
CAM_2_HEIGHT = 480
CAM_2_FPS = 30

#imu
IMU_TOPIC = "/oak_ffc_sync_publisher/imu"
IMU_PORT = 5602 

#dvl
DVL_IMU_TOPIC = "/dvl/imu"
DVL_IMU_PORT = 5603
DVL_VEL_TOPIC = "/dvl/velocity"
DVL_VEL_PORT = 5604
DVL_RANGE_TOPIC = "/dvl/range"
DVL_RANGE_PORT = 5605

# camera
class CameraStreamer:
    def __init__(self, topic, port, width, height, fps, target_ip):
        self.bridge = CvBridge()
        self.pipeline = self.create_pipeline(port, width, height, fps, target_ip)
        self.appsrc = self.pipeline.get_by_name(f'ros_source_{port}')
        self.subscriber = rospy.Subscriber(topic, Image, self.image_callback)
        rospy.loginfo(f"CameraStreamer: {topic} -> {target_ip}:{port}")

    def create_pipeline(self, port, width, height, fps, target_ip):
        gst_str = (
            f"appsrc name=ros_source_{port} format=time is-live=true do-timestamp=true ! "
            f"video/x-raw,format=BGR,width={width},height={height},framerate={fps}/1 ! "
            f"videoconvert ! x264enc tune=zerolatency speed-preset=superfast ! "
            f"rtph264pay ! udpsink host={target_ip} port={port}"
        )
        return Gst.parse_launch(gst_str)

    def image_callback(self, msg):
        try:
            cv_image = self.bridge.imgmsg_to_cv2(msg, "bgr8")
            data = cv_image.tobytes()
            buf = Gst.Buffer.new_wrapped(data)
            self.appsrc.emit("push-buffer", buf)
        except Exception as e: pass

    def start(self): self.pipeline.set_state(Gst.State.PLAYING)
    def stop(self): self.pipeline.set_state(Gst.State.NULL)

# UDP数据发送器
class UdpDataStreamer:
    def __init__(self, topic, msg_type, port, target_ip, callback_func):
        self.target_addr = (target_ip, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.subscriber = rospy.Subscriber(topic, msg_type, callback_func)
        rospy.loginfo(f"DataStreamer ({msg_type.__name__}): {topic} -> {target_ip}:{port}")

    def send_data(self, data_str):
        try:
            self.sock.sendto(data_str.encode('utf-8'), self.target_addr)
        except Exception as e:
            # 降低错误日志频率，避免刷屏
            # rospy.logerr_throttle(1.0, f"UDP send error: {e}")
            pass

    def stop(self):
        self.sock.close()

class AllStreamers:
    def __init__(self):
        # [修复 2] 为不同的 IMU 使用不同的回调函数
        self.imu = UdpDataStreamer(IMU_TOPIC, Imu, IMU_PORT, TARGET_IP, self.imu_cb)
        self.dvl_imu = UdpDataStreamer(DVL_IMU_TOPIC, Imu, DVL_IMU_PORT, TARGET_IP, self.dvl_imu_cb)
        self.dvl_vel = UdpDataStreamer(DVL_VEL_TOPIC, TwistStamped, DVL_VEL_PORT, TARGET_IP, self.vel_cb)
        self.dvl_rng = UdpDataStreamer(DVL_RANGE_TOPIC, Range, DVL_RANGE_PORT, TARGET_IP, self.rng_cb)

    def imu_cb(self, msg):
        q = msg.orientation
        self.imu.send_data(f"{q.x:.4f},{q.y:.4f},{q.z:.4f},{q.w:.4f}")

    # [修复 2] 新增 DVL IMU 专用回调
    def dvl_imu_cb(self, msg):
        q = msg.orientation
        self.dvl_imu.send_data(f"{q.x:.4f},{q.y:.4f},{q.z:.4f},{q.w:.4f}")

    def vel_cb(self, msg):
        v = msg.twist.linear
        self.dvl_vel.send_data(f"{v.x:.4f},{v.y:.4f},{v.z:.4f}")

    def rng_cb(self, msg):
        self.dvl_rng.send_data(f"{msg.range:.4f}")

    def stop_all(self):
        self.imu.stop()
        self.dvl_imu.stop()
        self.dvl_vel.stop()
        self.dvl_rng.stop()

def main():
    Gst.init(None)
    rospy.init_node('multi_streamer_node', anonymous=True)

    cam1 = CameraStreamer(CAM_C_TOPIC, CAM_C_PORT, CAM_C_WIDTH, CAM_C_HEIGHT, CAM_C_FPS, TARGET_IP)
    cam2 = CameraStreamer(CAM_2_TOPIC, CAM_2_PORT, CAM_2_WIDTH, CAM_2_HEIGHT, CAM_2_FPS, TARGET_IP)
    cam1.start()
    cam2.start()

    data_streamers = AllStreamers()

    rospy.spin()

    cam1.stop()
    cam2.stop()
    data_streamers.stop_all()

if __name__ == '__main__':
    main()