from zeep import Client
from threading import Lock
import xml.etree.ElementTree as ET


class WCFMes:
    _service = None
    _lock = Lock()

    _url = "http://172.30.31.110:8081/EagleMonoPCBA?singleWsdl"
    _url_bb = "http://172.30.31.110:8081/EagleMonoBB?singleWsdl"
    _binding = "{http://tempuri.org/}BasicHttpBinding_IFFTesterService"
    _address = "http://172.30.31.110:8081/EagleMonoPCBA"
    _address_bb = "http://172.30.31.110:8081/EagleMonoBB"

    def __init__(self, pcba = True):
        if not pcba:
            WCFMes._url = WCFMes._url_bb
            WCFMes._address = WCFMes._address_bb

    @classmethod
    def _get_service(cls):
        if cls._service is None:
            with cls._lock:
                if cls._service is None:  # double-check
                    client = Client(cls._url)
                    cls._service = client.create_service(cls._binding, cls._address)
        return cls._service

    @classmethod
    def routing_check(cls, sn, station):
        try:
            service = cls._get_service()
            info = service.GetUnitInfo(sn, station, "admin", "")

            if info["Id"] == 0:
                return True, info["Value"]
            else:
                return False, info["Value"]
        except Exception as e:
            cls._service = None
            return False, f"Error,{e}"

    @classmethod
    def save_result(cls, xml_info, station, sn, status):
        # xmlinfo = '''<?xml version="1.0" ?><BATCH TIMESTAMP="2026-03-24 14:47:53" SYNTAX_REV="1.0" COMPATIBLE_REV=""><FACTORY NAME="FS" LINE="" TESTER="MT7_test_3AA01ASC-01" FIXTURE="MT7_test_3AA01ASC-01" SHIFT="" USER="admin" /><PRODUCT NAME="Alpha" REVISION="1" FAMILY="" CUSTOMER="Alpha"/><REFS SEQ_REF="" FTS_REF="" LIM_REF="fftester.ini" CFG_REF="" CAL_REF="" INSTR_REF="" /><PANEL ID="Undef" COMMENT="" RUNMODE="PRODUCTION" TIMESTAMP="2026-03-24 14:47:53" TESTTIME="" WAITTIME="" STATUS="PASS"><DUT ID="TCPN D2F GP7 RKV9" COMMENT="" PANEL="" SOCKET="" TIMESTAMP="2026-03-24 14:47:53" TESTTIME="1" STATUS="PASS"><GROUP NAME="Alpha" STEPGROUP="" GROUPINDEX="" LOOPINDEX="" TYPE="" RESOURCE="" MODULETIME="" TOTALTIME="" TIMESTAMP="2026-03-24 14:47:53" STATUS="PASS" ><TEST NAME="Event Count" DESCRIPTION="" UNIT="" VALUE="9" HILIM="20" LOLIM="9" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/><TEST NAME="Start Reason" DESCRIPTION="" UNIT="" VALUE="1" HILIM="1" LOLIM="1" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/><TEST NAME="Heating Duration" DESCRIPTION="" UNIT="" VALUE="366" HILIM="366" LOLIM="366" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/><TEST NAME="Stop Reason" DESCRIPTION="" UNIT="" VALUE="2" HILIM="2" LOLIM="2" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/></GROUP></DUT></PANEL></BATCH>
        # '''
        try:
            service = cls._get_service()
            info = service.SaveResult(xml_info, station, "admin", "", sn, status)
            print(info)
            if info["Id"] == 0:
                return True, info["Value"]
            else:
                return False, info["Value"]
        except Exception as e:
            cls._service = None
            return False, f"Error,{e}"

    @classmethod
    def get_unit_data(cls, sn, station):
        results = {}
        try:
            status, info = cls.routing_check(sn, station)
            root = ET.fromstring(info)
            for unitData in root.findall("UnitData"):
                results[unitData.find("Name").text.strip()] = unitData.find("Value").text.strip()
            return status, results
        except Exception as e:
            cls._service = None
            return False, f"Error,{e}"

    @classmethod
    def get_wifi_ble_address(cls, sn, station):
        try:
            status, results = cls.get_unit_data(sn, station)
            return status, results["EagleMonoWIFIMAC"], results["EagleMonoBLEMAC"]

        except Exception as e:
            cls._service = None
            return False, f"Error,{e}", ""


# if __name__ == '__main__':
#     #Routing Check and get information from FlexFlow
#     sn = "NEM0045007F000400000092"
#     station = "MT2(Auto)_3AC02A"
#     # sn = "NEM0045007F000400000105"
#     mes = WCFMes()
#     status, info = mes.get_unit_data(sn, station)
#     if status:
#         pass
#         # print("allow to test in current test station")
#     else:
#         print(f"error:{status}, {info}")
# print(status, info)
# status, info = WCFMes.get_unit_data(sn, station)
# print(status, info)
# status, wifi,ble = WCFMes.get_wifi_ble_address(sn, station)
# print(status, wifi, ble)
# #save test result to Flexflow
# xmlinfo = '''<?xml version="1.0" ?><BATCH TIMESTAMP="2026-03-24 14:47:53" SYNTAX_REV="1.0" COMPATIBLE_REV=""><FACTORY NAME="FS" LINE="" TESTER="MT7_test_3AA01ASC-01" FIXTURE="MT7_test_3AA01ASC-01" SHIFT="" USER="admin" /><PRODUCT NAME="Alpha" REVISION="1" FAMILY="" CUSTOMER="Alpha"/><REFS SEQ_REF="" FTS_REF="" LIM_REF="fftester.ini" CFG_REF="" CAL_REF="" INSTR_REF="" /><PANEL ID="Undef" COMMENT="" RUNMODE="PRODUCTION" TIMESTAMP="2026-03-24 14:47:53" TESTTIME="" WAITTIME="" STATUS="PASS"><DUT ID="TCPN D2F GP7 RKV9" COMMENT="" PANEL="" SOCKET="" TIMESTAMP="2026-03-24 14:47:53" TESTTIME="1" STATUS="PASS"><GROUP NAME="Alpha" STEPGROUP="" GROUPINDEX="" LOOPINDEX="" TYPE="" RESOURCE="" MODULETIME="" TOTALTIME="" TIMESTAMP="2026-03-24 14:47:53" STATUS="PASS" ><TEST NAME="Event Count" DESCRIPTION="" UNIT="" VALUE="9" HILIM="20" LOLIM="9" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/><TEST NAME="Start Reason" DESCRIPTION="" UNIT="" VALUE="1" HILIM="1" LOLIM="1" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/><TEST NAME="Heating Duration" DESCRIPTION="" UNIT="" VALUE="366" HILIM="366" LOLIM="366" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/><TEST NAME="Stop Reason" DESCRIPTION="" UNIT="" VALUE="2" HILIM="2" LOLIM="2" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/></GROUP></DUT></PANEL></BATCH>
#         # '''

#     xmlinfo = '''<BATCH TIMESTAMP="2026-07-09 18:51:20" SYNTAX_REV="1.0" COMPATIBLE_REV="">
# <FACTORY NAME="FS" LINE="" TESTER="MT1(Auto)_3AC02A" FIXTURE="MT1(Auto)_3AC02A" SHIFT="" USER="admin"/>
# <PRODUCT NAME="Eagle Mono" REVISION="1" FAMILY="" CUSTOMER="Eagle Mono"/>
# <REFS SEQ_REF="" FTS_REF="" LIM_REF="fftester.ini" CFG_REF="" CAL_REF="" INSTR_REF=""/>
# <PANEL ID="Undef" COMMENT="" RUNMODE="PRODUCTION" TIMESTAMP="2026-07-09 18:51:20" TESTTIME="0" WAITTIME="0" STATUS="PASS">
# <DUT ID="NEM0045007F000400000092" COMMENT="" PANEL="0" SOCKET="0" TIMESTAMP="2026-07-09 18:51:20" TESTTIME="1" STATUS="PASS">
# <GROUP NAME="Control" STEPGROUP="" GROUPINDEX="1" LOOPINDEX="1" TYPE="" RESOURCE="" MODULETIME="0" TOTALTIME="0" TIMESTAMP="2026-07-09 18:51:20" STATUS="PASS">
# <TEST NAME="scan_vsn" DESCRIPTION="" UNIT="" VALUE="NEM0045007F000400000092" HILIM="NEM0045007F000400000092" LOLIM="NEM0045007F000400000092" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="TBBUID" DESCRIPTION="" UNIT="" VALUE="MT1(Auto)_3AC02A" HILIM="MT1(Auto)_3AC02A" LOLIM="MT1(Auto)_3AC02A" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vbus_power_off" DESCRIPTION="" UNIT="" VALUE="0.01" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vbus_power_on" DESCRIPTION="" UNIT="" VALUE="4.98" HILIM="5.2" LOLIM="4.8" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="power_on" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="PASS" LOLIM="PASS" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="power_on_current" DESCRIPTION="" UNIT="" VALUE="0.08" HILIM="30" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="power_on_current" DESCRIPTION="" UNIT="" VALUE="2.5" HILIM="2.6" LOLIM="2.4" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="fw_check" DESCRIPTION="" UNIT="" VALUE="4.0.1" HILIM="4.0.1" LOLIM="4.0.1" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="heater_enablement_power_on" DESCRIPTION="" UNIT="" VALUE="1002" HILIM="0000" LOLIM="0000" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="heater_enablement_power_on" DESCRIPTION="" UNIT="" VALUE="2.49" HILIM="2.6" LOLIM="2.4" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="heater_enablement_power_off" DESCRIPTION="" UNIT="" VALUE="0.02" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vdd3_power_on" DESCRIPTION="" UNIT="" VALUE="3.3" HILIM="3.4" LOLIM="3.2" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vdd3_power_off" DESCRIPTION="" UNIT="" VALUE="0.01" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vio_power_on" DESCRIPTION="" UNIT="" VALUE="3.45" HILIM="3.6" LOLIM="3.4" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vio_power_off" DESCRIPTION="" UNIT="" VALUE="0.01" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vd18_power_on" DESCRIPTION="" UNIT="" VALUE="1.81" HILIM="1.9" LOLIM="1.7" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vd18_power_off" DESCRIPTION="" UNIT="" VALUE="0.15" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vd11_power_on" DESCRIPTION="" UNIT="" VALUE="1.15" HILIM="1.2" LOLIM="1" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vd11_power_off" DESCRIPTION="" UNIT="" VALUE="0.01" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="tac_1v8_power_on" DESCRIPTION="" UNIT="" VALUE="1.8" HILIM="1.9" LOLIM="1.7" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="tac_1v8_power_off" DESCRIPTION="" UNIT="" VALUE="0.13" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="tac_2v8_power_on" DESCRIPTION="" UNIT="" VALUE="2.8" HILIM="2.9" LOLIM="2.7" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="tac_2v8_power_off" DESCRIPTION="" UNIT="" VALUE="0.17" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="dp2v5_power_on" DESCRIPTION="" UNIT="" VALUE="2.49" HILIM="2.6" LOLIM="2.4" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="dp3v5_power_on" DESCRIPTION="" UNIT="" VALUE="3.45" HILIM="3.6" LOLIM="3.4" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="dp3v5_power_off" DESCRIPTION="" UNIT="" VALUE="0.01" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vm_power_on" DESCRIPTION="" UNIT="" VALUE="3.43" HILIM="3.6" LOLIM="3.4" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="vm_power_off" DESCRIPTION="" UNIT="" VALUE="0.01" HILIM="1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="button_status_off" DESCRIPTION="" UNIT="" VALUE="0" HILIM="0" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="button_status_on" DESCRIPTION="" UNIT="" VALUE="1" HILIM="1" LOLIM="1" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="pre_charge_current" DESCRIPTION="" UNIT="" VALUE="135.49" HILIM="160" LOLIM="80" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="fast_charge_current" DESCRIPTION="" UNIT="" VALUE="2.06" HILIM="2.3" LOLIM="1.8" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="current_after_stop" DESCRIPTION="" UNIT="" VALUE="0.07" HILIM="130" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="disable_charge_current" DESCRIPTION="" UNIT="" VALUE="11.53" HILIM="28" LOLIM="5" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="haptic_on" DESCRIPTION="" UNIT="" VALUE="0.0135" HILIM="2" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="haptic_off" DESCRIPTION="" UNIT="" VALUE="3.3404" HILIM="2" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="imu_test" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="" LOLIM="" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="hall_sensor_on" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="" LOLIM="" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="hall_sensor_off" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="" LOLIM="" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="write_pca_dusn" DESCRIPTION="" UNIT="" VALUE="0045007F000400000092" HILIM="0045007F000400000092" LOLIM="0045007F000400000092" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# <TEST NAME="read_pca_dusn" DESCRIPTION="" UNIT="" VALUE="0045007f000400000092" HILIM="0045007f000400000092" LOLIM="0045007f000400000092" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
# </GROUP>
# </DUT>
# </PANEL>
# </BATCH>'''
#     xmlinfo = '''<BATCH TIMESTAMP="2026-07-21 10:25:26" SYNTAX_REV="1.0" COMPATIBLE_REV="">
#     <FACTORY NAME="FS" LINE="" TESTER="MT2(Auto)_3AC02A" FIXTURE="MT2(Auto)_3AC02A" SHIFT="" USER="admin"/>
#     <PRODUCT NAME="Eagle Mono" REVISION="1" FAMILY="" CUSTOMER="Eagle Mono"/>
#     <REFS SEQ_REF="" FTS_REF="" LIM_REF="fftester.ini" CFG_REF="" CAL_REF="" INSTR_REF=""/>
#     <PANEL ID="Undef" COMMENT="" RUNMODE="PRODUCTION" TIMESTAMP="2026-07-21 10:25:26" TESTTIME="0" WAITTIME="0" STATUS="PASS">
#     <DUT ID="NEM0045007F000400000105" COMMENT="" PANEL="0" SOCKET="0" TIMESTAMP="2026-07-21 10:25:26" TESTTIME="1" STATUS="PASS">
#     <TEST NAME="Fixture_ID" DESCRIPTION="" UNIT="" VALUE="None" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="scan_dut" DESCRIPTION="" UNIT="" VALUE="NEM0045007F000400000105" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="DUT_POWER_ON" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="DUT_CHIP_PROGRAMMING_FLASH_MP" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="DUT_POWER_CYCLE_FLASH" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_CAL_START" DESCRIPTION="" UNIT="" VALUE="wifi_mp_init_ok" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_SAVE_CAL_DATA" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_WRITE_EFUSE" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_CHECK_EFUSE_WRITE" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_FINISH" DESCRIPTION="" UNIT="" VALUE="wifi_mp_finish_ok" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="DUT_POWER_CYCLE_EFUSE" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="DUT_CHIP_PROGRAMMING_OP" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="DUT_POWER_CYCLE_OP" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_WIFI_CONNECT" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="wt_wifi_get_rssi" DESCRIPTION="" UNIT="" VALUE="-64" HILIM="-50" LOLIM="-85" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="wt_wifi_traffic" DESCRIPTION="" UNIT="" VALUE="0.0%" HILIM="0.1" LOLIM="0" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_WIFI_DISCONNECT" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="wt_wifi_reset" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_BT_PERIPHERAL_START" DESCRIPTION="" UNIT="" VALUE="04:8a:e1:11:eb:12" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_BT_CENTRAL_START" DESCRIPTION="" UNIT="" VALUE="2c:05:47:88:f2:ca" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_BT_CONNECT" DESCRIPTION="" UNIT="" VALUE="0" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_BT_CHECK_LINK" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_BT_DISCONNECT" DESCRIPTION="" UNIT="" VALUE="True" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_BT_STOP" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="WT_DUT_CLOSE" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="DUT_CHIP_PROGRAMMING_FLASH_MT" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     <TEST NAME="DUT_POWER_OFF" DESCRIPTION="" UNIT="" VALUE="PASS" HILIM="None" LOLIM="None" STATUS="PASS" RULE="EQ" TARGET="" DATATYPE="STR" COMMENT=""/>
#     </DUT>
#     </PANEL>
#     </BATCH>'''
# #     # Save PASS result to Flexflow
#     status, info = WCFMes.save_result(xmlinfo, station, sn, "PASS")
#     print(status, info)
# # Save FAIL result to Flexflow
# WCFMes.save_result(xmlinfo, station, sn, "FAIL")
