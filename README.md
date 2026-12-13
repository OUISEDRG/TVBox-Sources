# TVBox-Sources

FongMi 影视配置管理仓库 · 少而精 · 稳定优先 · V1.0

| 分类 | 真机播放正常（试用） | 新增待测试 | 正式审核通过 | 上限 |
|---|---:|---:|---:|---:|
| 电视剧 | 8 | 0 | 0 | 8 |
| 动漫 | 5 | 0 | 0 | 5 |
| 电影 | 7 | 0 | 0 | 8 |
| 短剧 | 5 | 0 | 0 | 5 |

当前为三轮真机反馈后的精简试用阶段。累计测试22个独立站点，18个正常、4个失败；preview.json 仅保留18个实测正常站点、25个分类名额。金蝉、星辰影视、1905电影、厂长影视人工隔离。电影剩1个名额，不自动引入未测试线路。四类固定主力不变，首轮筛选结束；tvbox.json 正式审核入口仍为空。

## 固定订阅
- [正式配置](https://raw.githubusercontent.com/OUISEDRG/TVBox-Sources/main/tvbox.json)
- [候选配置](https://raw.githubusercontent.com/OUISEDRG/TVBox-Sources/main/preview.json)
- sources/ 四类独立配置；主入口为平面去重列表，非客户端四标签页。

## 长期维护（冻结名单）
用户已确认保留现有18个实测正常节点，不再增加节点。电影名额保留1个空位。四类固定主力与全部接口、爬虫版本冻结，自动维护只更新 reports/health.json，绝不改写 registry、依赖或订阅。人工确认可隔离、恢复原节点；不能自动增加节点。
北京时间04:30检查固定依赖完整性、直连接口和爬虫依赖状态；10:00/22:00比较上游配置结构、已收录节点变化及上游最新版依赖哈希（只报告，不更换固定版本）。GitHub 定时可能延迟。上游变动、依赖不匹配、接口异常只生成待处理报告，不替换版本、不运行爬虫。JAR/Python 字节仅做 Git blob、长度、MD5（如上游提供）、SHA-256 计算，不执行，不代表安全审核。
直连接口检查分类、列表、详情，不获取视频；连续2个不同日期明确失败进入观察，3天提示重新测试。403、429、重定向、超时及网络异常记未知，不计为失败。17个爬虫节点仅检查固定依赖和上游定义，无法凭此判断真实播放，用户反馈单独保存。故障需要人工复测；主力人工隔离后生成器按已有规则排备用。
每次代码/配置提交触发只读真实联网检查；定时或手动任务仅提交报告，执行前后均运行检查与测试，禁止修改其他文件、禁止强制推送。手动支持 check/sync/health/preview/build/full，其中 preview/build 只检查冻结配置。自动报告出现 review_required 时请检查具体项目。

## 首批审核
2026-11-25 已读取五组候选配置，均未确认内容授权及依赖安全。qist 与高天流云 README 限制使用/转载并不保证合法性；肥猫、王二小、饭太硬为镜像，不能证明原内容授权。当前 0 个通过正式审核，禁止导入整包。根据用户后续确认，少量固定版本站点可在候选入口试用，明确标注未经审核；不自动进入正式入口。最新统计见 reports/health.json，来源见 config/upstreams.json。
首批真机反馈：量子（电视剧/电影）、赏月动漫、稀饭动漫、红果短剧、七猫短剧均正常；金蝉播放失败，人工隔离且须用户重测才能恢复。播放正常的站点使用 trial_verified 状态，保持原接口及固定依赖版本；未验证的新站点排序在其后。根据用户要求，从已实测正常的站点中设置四类试用主力；未测候选不参与主力排序。依赖来自 qist/tvbox 固定提交，未在 CI 执行、未安全审查、未确认内容授权。用户反馈仅代表其测试环境中的播放结果。请仅播放有权观看的内容。第三方代码有风险，建议使用隔离测试环境，不输入个人账号或敏感信息。

## 真机验收与正式上线
候选进入 preview 后：用户用 FongMi 检查首页、搜索、详情、实际播放、拖动和切集，提供站点名称/版本/结果/时间及主力选择。维护者确认授权、安全、兼容记录和人工评分（80+）后，将该站点 approved/playback_verified 设为 true、状态 active，运行 build/check 并提交。已收到三批播放反馈，单独存入 registry.json 和 reports/health.json，不等同于全部验收、授权或安全通过。未经反馈不得提前发布。背景为暖米白图片；全局主题、海报比例须客户端验证。

详见 AGENTS.md。运行：`python3 scripts/test.py`，`python3 scripts/sync.py --check`。

## 第二批真机结果
正常：看剧、懂片、独播影视、瓜子影视、爱看机器人、韩圈、巴士动漫、吉里动漫、花子动漫、河马短剧、围观短剧、好看短剧（12个）。失败：星辰影视、1905电影（2个）。所有正常线路原接口和依赖版本保持不变；失败站点须用户重测并明确解除隔离标志后才允许恢复。分类名额用于后台管理，客户端实际仍为平面列表。

## 第三批真机结果
一起影视（电视剧/电影）正常，保留为已验证备用源；厂长影视播放失败，人工隔离并移出订阅，保留原记录供未来明确重测。原17条正常线路及依赖版本、四类固定主力均保持不变。

## 四类试用主力（2026-11-25）
| 分类 | 主力 | 首选备用 |
|---|---|---|
| 电视剧 | 看剧 | 量子 |
| 动漫 | 赏月动漫 | 稀饭动漫 |
| 电影 | 量子 | 看剧 |
| 短剧 | 红果短剧 | 七猫短剧 |

本次由维护者按已有用户播放反馈、接口依赖差异及原顺序选定；没有长期稳定性对比或资源覆盖评分，不宣称上述站点实际优于其他已验证站点。`trial_primary_for` 为注册表唯一主力标记；四类主力按分类顺序排在平面候选列表前，剩余实测正常站点沿用原相对顺序，未测站点最后。若主力被人工隔离，生成器从同类已验证线路按注册表顺序选临时备用；未测站点不能自动接替。真实故障检测仍受已审核接口范围限制，客户端不会因此自动切换视频线路。正式订阅不变。

## 长期维护首次联网验收
2026-11-25 GitHub Actions 45490798548：18个保留节点定义未变，量子直连接口检查正常，17个爬虫节点仅依赖完整性通过；两份固定依赖的 Git blob、长度及适用的 MD5 匹配，已登记实测 SHA-256。此结果不是新的设备播放验证或安全审核。定时报告写入仍待首次实际执行。

## 日常使用验收决定（2026-11-25）
用户要求长期稳定性、第三方爬虫安全性及内容授权不再作为现有18条实测线路日常使用的阻塞项。此决定仅适用于冻结名单及固定依赖版本，不代表独立核查已经完成，不修改安全/授权审核事实或正式审核门槛，不授权新增节点、替换依赖、绕过访问控制。继续执行完整性、上游变化及接口监测，发现异常如实记录，实际播放结果与审核证据分别保存。

## 2026-11-29 上游跟随策略（取代旧版依赖冻结约定）
现有18个节点名单、排序及人工隔离锁不变；仅候选订阅跟随 qist/tvbox 的已验证结构更新，每日10:00/22:00自动同步，手动 full/sync 可立即检查。解析同一不可变提交，校验依赖 Git blob、大小、SHA-256 和 JAR 上游 MD5，构建及测试成功后原子 Git 提交。异常保留旧配置；未知站点、类型变化、新域名和未知依赖路径不自动导入。旧版真机反馈仍属原提交，新版本标记 release_retest_required，不代表新版本安全或真实播放已验证。正式入口不变，Git 历史可回滚。自动更新不执行第三方代码，不证明授权或安全。

## 2026-12-13: partial synchronization and temporary isolation

The frozen roster retains all 18 selected IDs. Guazi is temporarily isolated from the preview (17 visible); its previous successful playback feedback is preserved. The new ext origins are not approved. Updates may proceed for independent sites; a blocked site sharing the global JAR holds that dependency group as a unit rather than mixing incompatible pins. Structured ext objects are accepted only for explicit per-site approved HTTPS origin lists. The formal configuration is unchanged. A future manual review and device retest are required before restoring Guazi. Integrity checks do not prove playback, authorization, or code safety.
