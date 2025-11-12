import socket

LISTEN_PORT = 5602
LISTEN_IP = "0.0.0.0" # 监听所有 IP

print(f"IMU 接收端已启动，正在监听 UDP 端口 {LISTEN_PORT}...")

# 创建 UDP socket
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind((LISTEN_IP, LISTEN_PORT))

try:
    while True:
        # 接收数据
        data, addr = sock.recvfrom(1024)
        
        # 将数据解码为字符串
        data_str = data.decode('utf-8')
        
        # 解析数据
        try:
            parts = data_str.split(',')
            q_x = float(parts[0])
            q_y = float(parts[1])
            q_z = float(parts[2])
            q_w = float(parts[3])
            
            # 打印四元数
            print(f"IMU 四元数 [x, y, z, w]: [{q_x: .4f}, {q_y: .4f}, {q_z: .4f}, {q_w: .4f}]   \r", end="")
            
        except Exception as e:
            print(f"数据解析错误: {e}, 收到: {data_str}")

except KeyboardInterrupt:
    print("\n用户中断，正在关闭...")
finally:
    sock.close()