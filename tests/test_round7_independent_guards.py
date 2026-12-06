"""Independent R7 guards for source quantities, optional scope and typed typography."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
import technical_response as response

class IndependentRound7SourceGuards(unittest.TestCase):
    def decide(self,requirement,source):
        param={'id':'independent-r7','device_seq':91,'device':'独立测试设备','param_n':1,'star':False,'text':requirement}
        pages=[{'file':'参数确认函.pdf','kind':'confirm','page':1,'source':'text_layer','source_sha256':'b'*64,'verification_status':'auto_passed','needs_review':False,'text':source}]
        return judge.judge_one(param,pages,[])

    def test_configuration_optional_negative_and_unclosed_quantity_are_not_promises(self):
        cases=[
          ('说明书1套','可选仪器配置：\n1.说明书1套'),
          ('说明书1套','三、选配附件\n配置：\n1.说明书1套'),
          ('说明书1套','本页以下均为可选配置。\n二、仪器配置：\n1.说明书1套'),
          ('说明书1套','以下配置不提供\n配置：\n1.说明书1套'),
          ('说明书1套','二、可选配置\n1.说明书1套'),
          ('说明书1套','不配备以下仪器配置：\n1.说明书1套'),
          ('说明书1套','二、仪器配置：\n以下均不提供\n1.说明书1套'),
          ('说明书1套','二、仪器配置：\n1.未提供\n说明书1套'),
          ('说明书1套','二、仪器配置：\n1.说明书1套（需另购）'),
          ('说明书1套','二、仪器配置：\n1.推荐说明书1套'),
          ('主机1台','二、仪器配置：\n1.主机'),
          ('主机1台','二、仪器配置：\n1.主机0台'),
          ('主机1台','二、仪器配置：\n1.主机0.5台'),
          ('主机1台','二、仪器配置：\n1.主机1-2台'),
          ('主机1台','二、仪器配置：\n1.主机1套'),
          ('主机1台','二、仪器配置：\n1.一体化主机1台'),
          ('主机1台','二、仪器配置：\n1.主机1台\n2.主机2台'),
          ('主机1台','二、仪器配置：\n1.主机1台\n三、仪器配置：\n1.主机2台'),
          ('主机1台','1.主机1台'),
        ]
        for requirement,source in cases:
            with self.subTest(requirement=requirement,source=source):
                result=self.decide(requirement,source)
                self.assertNotIn(result['verdict'],('无偏离','正偏离'))

    def test_explicit_positive_configuration_remains_usable(self):
        for requirement,source in (
          ('主机1台','二、仪器配置：\n1.主机1台。'),
          ('说明书1套','二、仪器配置：\n1.说明书一套。'),
          ('6个样品池','4.1 基本配置：\n6个样品池\n4.2 可选配置：\nUSB模块1套'),
        ):
            with self.subTest(source=source):
                result=self.decide(requirement,source)
                self.assertEqual(result['verdict'],'无偏离')
                self.assertTrue(result['evidence'])

    def test_typography_never_changes_physical_or_qualifying_facts(self):
        cases=[
          ('功率范围：0—100mW','功率范围：0~100MW'),
          ('压力范围：0—100mPa','压力范围：0~100MPa'),
          ('温度范围：-20—100℃','温度范围：20~100℃'),
          ('温度范围：0—100℃','温度范围：100~0℃'),
          ('温度范围：RT+10—100℃','温度范围：10~100℃'),
          ('温度范围：0—100℃','温度范围：0~100K'),
          ('流量范围：0—100ml/min','流量范围：0~100ml/min（典型）'),
          ('流量范围：0—100ml/min','可选流量范围：0~100ml/min'),
          ('重复性：±0.1','重复性：-0.1~0.1'),
          ('接口：USB.LAN','接口：USB、LAN'),
          ('软件版本：A.B','软件版本：A、B'),
          ('精度：1.2℃','精度：1、2℃'),
        ]
        for requirement,source in cases:
            with self.subTest(requirement=requirement,source=source):
                formatted,proof=response.format_source_response(requirement,source)
                self.assertEqual(formatted,source)
                self.assertFalse(proof['applied'])

    def test_chinese_list_negation_and_order_are_preserved(self):
        requirement='具有红.黄.绿三色颜色状态指示灯'
        for source in ['不具有红、黄、绿三色颜色状态指示灯','具有绿、黄、红三色颜色状态指示灯','具有红、黄两色颜色状态指示灯']:
            with self.subTest(source=source):
                formatted,proof=response.format_source_response(requirement,source)
                self.assertEqual(formatted,source)
                self.assertFalse(proof['applied'])

if __name__=='__main__':unittest.main()
