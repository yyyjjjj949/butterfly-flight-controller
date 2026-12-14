import struct

class DeviceBus:
    def __init__(self, sda, scl, freq, timeout):
        assert (sda,scl,freq,timeout) == (4,5,400000,1500)
        self.config = b''

    def readfrom_mem(self, addr, reg, size):
        assert addr == 0x68
        if (reg, size) == (0x75,1):
            return b'\x68'
        assert (reg, size) == (0x19,4)
        return self.config

    def writeto_mem(self, addr, reg, data):
        assert addr == 0x68
        if reg == 0x6b:
            assert data == b'\x01'
        else:
            assert reg == 0x19 and data == b'\x09\x04\x10\x10'
            self.config = data

    def readfrom_mem_into(self, addr, reg, into):
        assert (addr,reg,len(into)) == (0x68,0x3b,14)
        into[:] = struct.pack('>hhhhhhh',0,0,4096,0,164,0,0)


def Pin(n):
    return n

SoftI2C = DeviceBus
