# Windows 桌面版

[直接下载 Windows x64 EXE](https://github.com/XMLL-collab/ECO-lianjinlao/releases/latest/download/ECO-lianjinlao-Windows-x64.exe) · [发布记录和校验文件](https://github.com/XMLL-collab/ECO-lianjinlao/releases/latest)

## 首次使用

1. 双击 `ECO-lianjinlao-Windows-x64.exe`。单文件版内置 Python、程序依赖、物品目录及两组离线演示。首次启动需要几秒钟。当前版本没有 Windows 代码签名。
2. 首屏显示**离线演示 · 虚构行情**。切换「十粉上红」或「五红刀套」时也会加载对应示例。离线演示只使用固定的样例池，真实查询按你选的范围执行。
3. 填写你自己的 ECO 开放平台 Partner ID。在「RSA 私钥」旁选择「导入文件」或「粘贴」。支持未加密的 RSA PEM，也支持纯 Base64 私钥内容。需要有在售查询权限，其他平台的 App Key 和 Secret 无法代替。不要把这些信息发到 GitHub 或聊天中。
4. 如果希望下次自动填入，在自己的电脑上点一次「加密保存授权」。跳过这一步，输入的授权仅供本次使用。
5. 点击「一键自动配炉」。默认按收益率排序，单炉预算 2000 元，卖出费率为 0 的假设值。按自己的交易条件调整费率，例如输入 1 代表 1%。可点击「选择范围」搜索收藏品或皮肤。十粉默认查蛇噬和反冲，五红默认查死手、二代、三代及猎杀、鲍伊。
6. 等待查询材料、搜索组合、查询产物、计算期望和复核挂单。阶段进度分别计数，可取消。网络请求进行中时，取消会等待当前请求结束。查询失败会保留上一次结果，并标注来源。确认右上角标签为 ECO 挂价及时间再查看真实结果。

![离线演示窗口](desktop.png)

## 在这台电脑上记住授权

- 点击「加密保存授权」后，桌面版会在本机检查 Partner ID 和 RSA 私钥格式，把两者一起通过 [Windows DPAPI](https://learn.microsoft.com/zh-cn/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) 加密，存放在 `%LOCALAPPDATA%\ECO-lianjinlao\credentials.dpapi`。下次在同一台电脑、同一 Windows 账户下打开，程序会自动填入，私钥以圆点显示。启动只运行离线演示，点击「一键自动配炉」才会联网验证授权和查询行情。
- 每个 Windows 账户保存一组授权。换号或更换密钥时，重新填写后再点「加密保存授权」即可覆盖。格式检查或加密失败时不会写入新授权。
- 「清空输入」仅清空当前窗口。点击「忘记授权」会清空当前输入并删除本机的授权文件。删除 EXE 会保留该文件。如果程序已删除，也可以手动删除上述文件。原始 PEM 文件、剪贴板历史与 ECO 平台上的授权不会随之删除。
- 当前 Windows 账户下运行的其他程序也可能读取并解密授权。请勿在共用账户中保存。换电脑或更换系统账户时请重新输入。如果文件损坏或无法解密，程序将提示重新填写，仍可使用离线演示。
- 该功能仅适用于 Windows 桌面版，命令行继续使用原有的环境变量和密钥文件。

## 读懂结果

- 点击主计划或备选，切换「材料清单」与「产物概率」。双击或使用 Ctrl+C 复制选中行。小窗口可横向或纵向滚动。选中方案后，底部也会显示配比。
- 多炉主计划已去重，备选可能与主计划共用材料。方案按单炉预算筛选。缺少任何产物对应报价的组合跳过。挂价没有锁定，过期后请重查。
- 查看 [算法口径](../skills/cs2-tradeup-ev/model.md) 了解概率、磨损、剪枝和费用假设。收益率可以是负值。程序仅查价和计算，不会操作库存或下单。
- 导出的 HTML 适合离线阅读，JSON 适合自行分析。报告含报价、磨损与材料编号，分享前请自行检查。桌面版不把授权写入报告。私钥在本机签名，API 请求携带 Partner ID、签名和行情参数。使用剪贴板粘贴后，请留意自己的剪贴板历史和同步设置。

## 排查问题

如果输入区显示不全，滚动左栏或最大化窗口。若查询被拒，检查 Partner ID、私钥配对、平台接口权限、IP 白名单和调用频率。连接失败时确认网络和代理可用。超过 30 分钟或缺价较多时，减少所选池数再试。首次可仅选蛇噬单池。

## 校验与本地构建

在下载目录运行以下 PowerShell 命令，与同一发布页的 `SHA256SUMS.txt` 核对。可运行内置离线自检，退出码 0 表示通过。

```powershell
Get-FileHash .\ECO-lianjinlao-Windows-x64.exe -Algorithm SHA256
$p = Start-Process -FilePath .\ECO-lianjinlao-Windows-x64.exe -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
$p.ExitCode
```

从源码运行或构建需要 Windows x64、含 Tcl/Tk 的 64 位 Python 3.12 和 pip。请在项目根目录执行。打包时无需提供任何 ECO 授权。自检在临时目录中用临时生成的测试私钥验证加密保存、自动填入和删除，使用演示行情检查两种配炉模式。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tools/requirements-build.txt
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -X utf8 desktop/app.py
.\.venv\Scripts\python.exe -X utf8 tools/build_windows.py
```

构建脚本在 `dist` 生成 EXE 和 SHA-256 校验文件。许可信息可通过桌面版「关于」查阅。
