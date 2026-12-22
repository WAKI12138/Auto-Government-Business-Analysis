# Harness 0.3.0-rc.4 兼容修订

当前发布保留Agent版本1.5.2-integration.2，适配目标限定为Harness 0.3.0-rc.4。此前0.2系列预设的部分子代理接口已经变化，因此不能仅放宽版本范围。

## 改动

- `dsh-tool-subagent-control/list-agents` 已不再作为包子路径导出；使用 `dsh-tool-subagent-control` 内置注册的列表工具。
- 子代理改用 `modelSelection: true`、`modelDiscovery: true`，移除旧 `modelSelectionSettings` 与 `backgroundMode` 字段。
- `package.json` 精确声明 `@deepseek-ai/dsh: 0.3.0-rc.4`。不使用版本豁免，也不改Harness自身安装文件。
- 重新生成 `cordis.patch.yml` 和 `pipeline-root.txt`。五个Skill、Gate 0—3、第一轮交付与第二轮补证规则、四列/九列表及Draw.io主成果保持原样。

## 使用

1. 用已有Python在工程根目录运行 `python scripts/prepare_bundle.py`，再运行 `python scripts/prepare_bundle.py --check`。
2. 保存当前对话后重启Harness。插件管理中确认 `@local/gov-pipeline` 来源为当前工程；若旧配置仍保留，按客户端界面重新加载或重新安装本工程的 `distribution/gov-pipeline`。
3. 新建“政务流程梳理”会话，工作目录选择工程外的业务目录。
4. 先发送：“请报告实际工程路径，实际加载五个Skill并检查工具可用性，本次只检查环境，不创建案件或批准Gate。”
5. 环境确认后再开展业务测试。旧会话可能保留旧预设，不能作为新版加载证明。

## 离线接口检查（维护人员）

脚本使用已安装Harness的真实模块、配置Schema和版本兼容函数，不读取模型账号、不调用模型、不改profile。

```powershell
$harnessExe = "<Harness安装目录>\DeepSeek Harness.exe"
$hostRoot = "<Harness安装目录>\resources\app.asar\dsh"
$priorElectronMode = $env:ELECTRON_RUN_AS_NODE
try {
    $env:ELECTRON_RUN_AS_NODE = "1"
    & $harnessExe scripts/check_harness_compat.cjs $hostRoot
} finally {
    if ($null -eq $priorElectronMode) { Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue }
    else { $env:ELECTRON_RUN_AS_NODE = $priorElectronMode }
}
```

离线检查通过仅证明当前宿主中的模块可解析、配置Schema接受、五个Skill副本一致；不等于实际会话已加载、模型已调用技能或真实案件已验收。程序回归由 `python scripts/verify_project.py` 单独检查。

## 版本说明

0.3.0-rc.4官方兼容检查启用了 `includePrerelease`，旧范围 `>=0.2.0-rc.2 <0.3.0` 可能允许该预发布版通过版本检查；这不代表已移除的接口仍可用。本次修复的是预设接口，并明确收窄适配目标。

当前发布以本仓库源码为准。再次分发时包含本次源码修改，并让接收者在自己的解压位置重新准备Bundle配置；本机生成的路径配置不上传GitHub。

## 本次验证结果

- Harness 0.3.0-rc.4实际模块解析及配置Schema：25项通过，0错误。
- Bundle准备与配置检查：通过，五个Skill源文件与发布副本一致。
- Python 3.10.11工程自检：102项合成回归测试全部通过。
- 新建Harness会话的技能调用、模型分析及真实业务验收：尚未执行。请按上面的新会话检查步骤验证，不能把离线通过写为业务验收通过。

## 官方依据与版本口径

- [官方0.3.0-rc.1发布说明](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.3.0-rc.1)说明会话等旧接口已弃用，自定义配置和扩展须迁移。
- [官方0.3.0-rc.4发布说明](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.3.0-rc.4)及[npm官方包元数据](https://registry.npmjs.org/@deepseek-ai%2Fdsh)是当前版本依据。核对时latest与next均为0.3.0-rc.4，未发布无rc后缀的0.3.0正式版。
- 已查阅的官方发布说明及npm元数据未给出“整个0.2系列统一停用”的公告或日期。因此本项目表述为“当前部署迁移到0.3系列、不再声明0.2兼容”，不把接口弃用推断成平台停止服务。
- Harness版本为0.3.0-rc.4；Agent包版本仍为1.5.2-integration.2，两者是不同版本号。版本声明暂时精确匹配已经检查的宿主，未来发布的0.3版本需重新核对接口。
