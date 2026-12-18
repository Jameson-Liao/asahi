"""eagle fixture driver"""

import serial
import time


class UARTTimeoutError(Exception):
    pass


class UARTCommunicationError(Exception):
    pass


class EagleFixture:
    def __init__(self, connection, logger):
        self.connection = connection
        self.logger = logger

    def connect(self):
        self.connection.connect()
        time.sleep(0.2)

    def out1_on(self):
        return self.connection.send_receive("SET OUT,1,1\r\n")

    def out1_off(self):
        return self.connection.send_receive("SET OUT,1,0\r\n")

    def out2_on(self):
        return self.connection.send_receive("SET OUT,2,1\r\n")

    def out2_off(self):
        return self.connection.send_receive("SET OUT,2,0\r\n")

    def get_in1(self):
        in_status = self.connection.send_receive("GET IN,1\r\n")
        self.logger.debug(f"get_in status:{in_status}")

    def v_short(self):
        self.out1_on()
        self.out2_off()

    def v_open(self):
        self.out1_off()
        self.out2_on()

    def close(self):
        return self.connection.close()


class EagleFixtureA:
    def __init__(self, port, baudrate=9600, timeout=2.0):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.idle_interval = 0.2
        try:
            # self.ser = serial.Serial(port, baudrate, timeout=timeout)
            self.ser = serial.Serial()
            self.ser.port = port
            self.ser.baudrate = baudrate
            self.ser.timeout = timeout
        except Exception as e:
            raise UARTCommunicationError(f"初始化串口失败: {e}")

    def send(self, data):
        """
        发送数据：支持bytes，list[int]（自动转bytes），str（自动转utf-8 bytes）
        """
        try:
            to_send = (data + "\r\n").encode()
            self.ser.write(to_send)
        except Exception as e:
            raise UARTCommunicationError(f"发送数据失败: {e}")

    def receive(self, timeout=None):
        """
        连续接收数据，直到空闲idle_interval后自动返回，或总超时timeout
        """
        res = self.ser.readline().decode().strip()
        return res

    def send_receive(self, data, timeout=None):
        timeout = timeout if timeout is not None else self.timeout
        try:
            self.send(data)
            time.sleep(0.15)
            return self.receive(timeout)
        except (UARTTimeoutError, UARTCommunicationError) as e:
            raise

    def open(self):
        self.ser.open()
        print(f"serial is open:{self.ser.is_open}")

    def close(self):
        self.ser.close()


# eagle = EagleFixtureA(port="COM30")
#
# eagle.open()
# print(eagle.send_receive(r"SET OUT,1,0"))
# print(eagle.send_receive(r"SET OUT,2,1"))
# eagle.close()
