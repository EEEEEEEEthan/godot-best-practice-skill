# GDScript 紧凑风格（本项目唯一权威）

写或改 `.gd` 时以本文件为准。`entries/style-guide.md` 是上游 Godot 官方风格指南，本文件**显式覆盖**它下面三条；没被覆盖的部分照上游执行。

| 上游条款 | 上游要求 | 本项目要求 |
| --- | --- | --- |
| `entries/style-guide.md:217`「空行」 | 函数 / 类定义前后各留两行空行，函数内用一行空行分隔逻辑块 | **一个空行都不写** |
| `entries/style-guide.md:238`「行宽」 | 单行尽量不超过 100 字符 | 不设行宽，换行只为可读性，不为凑宽度拆行 |
| `entries/style-guide.md:391`「空白」 | 运算符两侧、逗号后各留一个空格 | **符号运算符两侧、括号 / 逗号 / 冒号旁都不写空格**；只有词运算符（`and` / `or` / `not` / `in` / `is` / `as` / `await`）之间、以及换行续写时行首的那个运算符之后留恰好一个空格 |

## 规则

1. **缩进只用 Tab**，行首不出现空格。
2. **不留空行**：文件里没有空行，函数之间、逻辑块之间也不留。
3. **不写 `#` 注释**：说明性文字写进 `docs/`（性能取舍进 `docs/perf/`）或技能条目，不留在源码里。
4. **不写多余空格**：符号运算符（`=` `==` `+=` `->` `<<` 等）两侧不写；`(` `[` `{` 之后、`)` `]` `}` 之前、`,` `:` 两侧（字典字面量也写 `{"a":1}`）不写；不留行尾空白，不写连续空格。
5. **字符串原样**：字符串字面量、多行字符串、内嵌 shader 代码内部逐字保留，上面四条都不适用。
6. **范围**：只覆盖 `.gd`。`*.gdshader`（约 100 个文件）暂不适用，要覆盖另立单。

## 判据

机械判据只有一份：`python tests/tools/style_lint.py --check`，由 `.engine_test.py` 收尾调用（`--ci` / `--full` 判 ERROR，a 档只提示）。上限是 `VIOLATION_CEILING = 0`，只许降。改完先跑 `python tests/tools/style_lint.py` 看逐行清单。

## 正例

```gdscript
signal walker_arrived(walker_id:int,destination_tile:Vector2i,payload:Variant)
const COLUMNS:=64
func tile_of(position:Vector2i)->int:
	return position.y*COLUMNS+position.x
func ratio_of(value:float,minimum:float,maximum:float)->float:
	var span:=maximum-minimum
	if span<=0.0:
		return 0.0
	return clampf(value-minimum,0.0,span)/span
func total_of(values:Array[float])->float:
	var total:=0.0
	for value in values:
		if value>0.0 and value<1.0:
			total+=value
	return total
```

## 反例

```gdscript
# 这里解释一段逻辑：整行注释本身就违规

func ratio_of( value: float, minimum: float, maximum: float ) -> float:
    var span = maximum - minimum
    if span <= 0.0:
        return 0.0
    return clampf(value - minimum, 0.0, span) / span
```

逐条对上：空行；`#` 注释；整段用空格缩进；`(` 之后 `)` 之前、`,` `:` 两侧有空格；`->` `=` `-` `/` 两侧有空格。

## 为什么这么严

ZEUS-2 已把全仓 1178 个 `.gd` 按这个口径清过一遍；此后一天 `roads/walker_simulation.gd` 就长出 4 行注释与 4 行空行。只写文档必漂，所以判据进了 `.engine_test.py` 的收尾。
