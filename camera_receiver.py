import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gst

def main():
    Gst.init(None)

    # 这是接收端管线：
    # udpsrc 监听 5600 端口 -> 
    # rtph264depay 解包 -> 
    # avdec_h264 解码 -> 
    # autovideosink 显示
    gst_str = (
        "udpsrc port=5600 ! "
        "application/x-rtp, media=video, clock-rate=90000, encoding-name=H264 ! "
        "rtph264depay ! "
        "avdec_h264 ! "
        "videoconvert ! "
        "autovideosink"
    )

    print(f"GStreamer 接收端管线: {gst_str}")
    pipeline = Gst.parse_launch(gst_str)

    pipeline.set_state(Gst.State.PLAYING)
    print("GStreamer 接收端已启动，正在等待视频流...")

    try:
        # 等待管线结束或
        bus = pipeline.get_bus()
        msg = bus.timed_pop_filtered(Gst.CLOCK_TIME_NONE, Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if msg:
            if msg.type == Gst.MessageType.ERROR:
                err, debug = msg.parse_error()
                print(f"Error received: {err.message} - {debug}")
            elif msg.type == Gst.MessageType.EOS:
                print("End-of-stream reached.")
    except KeyboardInterrupt:
        print("用户中断，正在停止...")
    
    pipeline.set_state(Gst.State.NULL)

if __name__ == '__main__':
    main()