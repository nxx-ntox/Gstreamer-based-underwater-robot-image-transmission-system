#!/usr/bin/env python3
import cv2
import gi
import numpy as np
import sys

# 请求 Gst (主库) 和 GstApp (App 库)
gi.require_version('Gst', '1.0')
gi.require_version('GstApp', '1.0')
from gi.repository import Gst, GstApp

def main():
    # 初始化 GStreamer
    Gst.init(None)
    
    print("正在创建 GStreamer 管道...")

    GST_PIPELINE = (
        "udpsrc port=5600 ! "
        "application/x-rtp, media=(string)video, clock-rate=(int)90000, encoding-name=(string)H264 ! "
        "rtph264depay ! h264parse ! decodebin ! "
        "nvvidconv ! "  # NVIDIA 转换器 (处理硬件内存)
        "videoconvert ! " # 通用转换器 (转为 BGR)
        "video/x-raw, format=BGR ! "
        "appsink name=appsink drop=true max-buffers=1 emit-signals=false"
    )

    # 启动 GStreamer 管道
    try:
        pipeline = Gst.parse_launch(GST_PIPELINE)
    except Exception as e:
        print(f"GStreamer 管道创建失败: {e}")
        print("请检查 GStreamer 插件 (gst-plugins-good, bad, ugly, libgstreamer-plugins-base1.0-dev) 是否已安装。")
        return

    # 获取 appsink 元素
    appsink = pipeline.get_by_name("appsink")
    if not appsink:
        print("错误: 找不到 'appsink' 元素。")
        return
        
    # 'pull-sample' (拉取) 模式
    appsink.set_property("emit-signals", False)
    appsink.set_property("max-buffers", 1) # 只保留最新的一帧
    appsink.set_property("drop", True) # 如果缓冲区满了，丢弃旧的

    # 启动管道
    pipeline.set_state(Gst.State.PLAYING)
    print("GStreamer 管道已启动... 正在等待视频流 (来自 5600 端口)")
    print("一个 OpenCV 窗口将会弹出。按 'q' 键退出。")

    try:
        while True:
            # pull_sample() 现在应该可以被正确找到了
            sample = appsink.pull_sample()
            
            if sample:
                # --- 从 GStreamer 缓冲区读取数据 ---
                buf = sample.get_buffer()
                caps = sample.get_caps()
                
                st = caps.get_structure(0)
                width = st.get_value("width")
                height = st.get_value("height")

                success, map_info = buf.map(Gst.MapFlags.READ)
                if not success:
                    print("错误: 无法映射 GStreamer 缓冲区")
                    continue

                frame = np.ndarray(
                    (height, width, 3),
                    buffer=map_info.data,
                    dtype=np.uint8
                )
                
                frame_copy = frame.copy()
                
                buf.unmap(map_info)
                
                # --- 使用 OpenCV 显示帧 ---
                cv2.imshow("ArduSub Stream (按 'q' 退出)", frame_copy)

                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break
            
    except KeyboardInterrupt:
        print("\n检测到 Ctrl+C，正在退出...")
    except Exception as e:
        print(f"运行时发生错误: {e}")
    
    finally:
        # 清理
        print("正在停止 GStreamer 管道...")
        pipeline.set_state(Gst.State.NULL)
        cv2.destroyAllWindows()
        print("退出。")

if __name__ == "__main__":
    main()