# 紧凑风格（所有语言）

写或改任何代码（GDScript、C#、Python、Shell 等）都以本文件为准：尽可能不要空行、不要空格、完全不要注释；只有语言语法本身强制要求的才保留。命名、代码顺序、静态类型等其余规范见 [entries/style-guide.md](entries/style-guide.md)。

## 规则

1. **缩进只用 Tab**（语法要求缩进的语言如 Python、YAML 按语法来），行首不出现空格。
2. **不留空行**：文件里没有空行，函数之间、逻辑块之间也不留。
3. **不写注释**：代码的命名本身就应该准确表达意图，注释是多余的；背景与设计说明写进文档或技能条目，不留在源码里。不写 `//`、`#`、`##`、`/* */`、`///` 等任何注释形式，也不写文档注释（docstring、XML 文档注释）。
4. **尽量不写空格**：符号运算符（`=` `==` `+=` `->` `<<` 等）两侧不写；`(` `[` `{` 之后、`)` `]` `}` 之前、`,` `:` 两侧不写（字典字面量也写 `{"a":1}`）；不留行尾空白，不写连续空格，不用空格竖向对齐。
5. **语法强制的保留**：词运算符之间（GDScript 的 `and` / `or` / `not` / `in` / `is` / `as` / `await`）、关键字与标识符之间（`func name`、`var x`、`class A`）、语言要求的空白与换行，必须保留。
6. **语法强制的例外**：语言语法本身要求的内容不算违规，例如 shebang（`#!/usr/bin/env python3`）、编码声明、GDScript 与 C# 的 `#region` / `#endregion`、`@tool` 之类的注解。
7. **字符串原样**：字符串字面量、多行字符串、内嵌 shader 代码内部逐字保留，上面几条都不适用。

## 判据

直接对照本文件的规则 1 至 7 逐条检查。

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

```python
def ratio_of(value,minimum,maximum):
	span=maximum-minimum
	if span<=0:
		return 0.0
	return min(max(value-minimum,0.0),span)/span
```

## 反例

```gdscript
# 这里解释一段逻辑：注释本身就违规

func ratio_of( value: float, minimum: float, maximum: float ) -> float:
    var span = maximum - minimum
    if span <= 0.0:
        return 0.0
    return clampf(value - minimum, 0.0, span) / span
```

逐条对上：注释；空行；整段用空格缩进；`(` 之后 `)` 之前、`,` `:` 两侧有空格；`->` `=` `-` `/` 两侧有空格。

## 为什么这么严

只写文档必漂。代码里一旦长出注释与空行，下一次改动就会把规则冲掉，所以判据要挂到项目的收尾检查里，而不是只靠文档约束。
