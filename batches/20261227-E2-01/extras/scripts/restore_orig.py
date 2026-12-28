"""Write the original 2026-09-17 image back into the PL and check that it answers. Runs as root on the board."""
import sys, time, hashlib, json
sys.path.insert(0, '/home/xilinx/puf')
import puf_server_apuf_ff_20260917 as fw
BIT = '/home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit'
assert hashlib.sha256(open(BIT, 'rb').read()).hexdigest() == '224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd'
fw.load_bitstream(BIT, 'puf_flam'); time.sleep(0.5)
m = fw.Mmio(0x40000000)
print(json.dumps({'restored': BIT, 'state': open('/sys/class/fpga_manager/fpga0/state').read().strip(), 'cfg_0x10': '0x%08X' % m.read(0x10),
                  'uptime_s': float(open('/proc/uptime').read().split()[0])}))
assert m.read(0x10) == 0x00080804
