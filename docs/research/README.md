# 聆声设计依据

## 同类产品与本项目的选择

| 一手资料 | 公开说明的能力 | 对聆声的设计影响 |
| --- | --- | --- |
| [华为小艺帮接 2.0](https://consumer.huawei.com/cn/support/content/zh-cn16081676/) | 可按对象、时段自定义场景，理解预设回复并交流，结束后查看通话摘要。 | 以通话中地点变化作为验收点，检查新的投递承诺是否有本人的当轮同意。 |
| [Google Pixel Call Screen](https://support.google.com/pixelphone/answer/9118387) | 在适用设备和地区，可以查看筛选对话并点选建议答复。 | 点击本身不能说明用户同意了哪个地点；确认操作需要绑定当时看到的请求。 |
| [Rogervoice](https://rogervoice.com/en/) | 提供听障通话字幕和转写回看。 | 保留原话，让用户核对助手何时按预设答复、何时取得本人授权、哪条已被更正。 |

以上比较基于产品公开说明。团队尚未用同一组配送脚本实测这些产品，因此不据此声称其他产品无法处理地点变更。

## 云端接口与实测边界

- [华为云 SIS 一句话识别](https://support.huaweicloud.com/api-sis/sis_03_0094.html)和[区域终端节点](https://support.huaweicloud.com/api-sis/sis_03_0004.html)用于核对可选录音识别请求。服务端环境变量见根 README；真实租户调用尚待验证。
- [SIS 语音合成接口](https://support.huaweicloud.com/api-sis/sis_03_0111.html)是后续云端播报的参考。当前演示使用随项目提供的固定 WAV。
- [第十一届大赛手册](https://e-file.huawei.com/marketingcloud/pep/asset/20000001/Material/d669576d54064e609b5b87924aa24be2/M3T1A669N1301556209789747400/华为ICT大赛手册2026-2027.pdf)用于查阅赛事背景。报名状态和提交日期以参赛账号与校内通知为准。

## 可复查的项目资料

[双页面演示](../demo/README.md)说明复现步骤和预期回执。[服务端测试](../../tests/test_calls.py)检查状态转换和并发；[浏览器测试](../../tests/browser.cjs)从真实页面操作验证音频事件。截图与测试均使用合成对话。
