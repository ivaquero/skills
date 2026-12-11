# 验证闭环与改动安全线

复现图不是"跑出来就完"，每批都要走完预览→接线→编译→图页目检，且批量改动有红线。

## 目录

1. 预览与判收
2. typst 接线两条铁律
3. 全书验证三件套
4. PDF 内中文定位
5. 批量文本替换安全线
6. PowerShell 5.1 环境约束
7. 交付惯例

## 1 预览与判收

```powershell
rsvg-convert -w 470 images\NAME.svg -o "$env:TEMP\prev.png"   # 按正文显示宽度判可见性
```

- **验收一律按正文实际嵌入宽度**（典型 470px），原尺寸下"看着还行"不作数。
- 反复调参的图（密度/线宽/字号）保存每版预览对比，别凭 svg 源码想象效果。

## 2 typst 接线两条铁律

1. **图题必须用方括号 content 形态** `caption: [ … ]`。双引号字符串里 `$…$` **不渲染**（直接印出美元符）。
2. **图题内数学用紧贴式** `$x$`。`$ x $`（两侧带空格）会被解析成**带编号的 display 公式**，凭空多出伪公式编号且断行。

```typst
# 对
figure(image("images/x.svg", width: 60%), caption: [闭轨 $|c+1|=1/4$ 处外切])
```

## 3 全书验证三件套

每批改动收尾必跑，与既有基线对比：

```powershell
typst compile --root . dynamics.typ _review_check.pdf   # 0 error；用完必删
pdfinfo _review_check.pdf | Select-String Pages          # 页数不漂移
julia --project=julia/Dynamics -e 'using Pkg; Pkg.test()'
```

- 再抽查图所在页：`pdftoppm -f N -l N -r 110 -png` 目检图、题、正文公式联动。
- 若改了项目内包的 export：**元测试会要求每个导出函数被测试源码直接调用**，不同步补断言必红。

## 4 PDF 内中文定位

`pdftotext` 经 PowerShell 管道中文**全乱码**。唯一可靠路径：

```powershell
pdftotext _review_check.pdf "$env:TEMP\all.txt"
$t = [System.IO.File]::ReadAllText("$env:TEMP\all.txt", [System.Text.Encoding]::UTF8)
($t -split "`f") | Select-String '图题锚点'   # `f 是分页符，下标+1≈页码（有前置页偏移）
```

## 5 批量文本替换安全线

一次真实事故：.NET 替换串里 `$(` 被当作组引用求值，28 行图题数学内容毁成字面垃圾。规则：

1. 替换串含 `$` 时**必须用 PowerShell 单引号原义字符串**（双引号串也会先展开）。
2. 先跑"只报告不改写"的干运行，核对命中清单与预期一致再动手。
3. 写回后 `git diff --stat` 核对改动文件集 = 预期文件集；无正当改动的文件必须与 HEAD 零 diff。
4. 恢复手段：中文锚点 + `git show <commit>:<file>` 输出到文件再比对（管道直读中文乱码）。

## 6 PowerShell 5.1 环境约束

- **无 `&&` / `||` / 三元**：分行写，或用 `;` + 显式 `$LASTEXITCODE` 判断。
- **中文路径参数在 `git diff --` 下会静默失配**（返回空不报错）：验证改动用通配 `git diff --stat -- '*.typ'`。
- 跑图脚本一律 `julia --project julia/XXX.jl`，cwd 必须是仓库根。

## 7 交付惯例

- 脚本头部注释声明产物：`# 输出：images/NAME.svg`，与溯源预检脚本对账。
- 每复现一幅：正文 `png→svg` 接线 + 图题按新图重写 + README 计数同步（脚本数/有源图数/无源遗留数）。
- **不代用户 commit**；用户验收后自行提交并删原 png。
- 临时产物（预览 png、_review_check.pdf、转写 txt）用后即删。
