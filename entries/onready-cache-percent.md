# 访问 unique 节点：默认直接用 `%`，热频代码按需 `@onready`

## 默认

子节点用场景 unique 名时，**直接 `%UniqueName`**，尽量不用 `@onready`。`%` 只解析**本 tscn** 里的 unique 节点，跨子 tscn 或外部 tscn 一律走对方根上的公开 API，见 [unique-name-only-within-same-tscn.md](unique-name-only-within-same-tscn.md)。

```gdscript
@export var label_text:String="":
	set(value):
		label_text=value
		if not is_node_ready():await ready
		%Label.text=value
```

## 何时才用 `@onready` 缓存

仅在热频代码（如高频 `_process` / `_physics_process`）且确认查找构成性能开销时，才用 `@onready` 缓存本 tscn 的 `%UniqueName`（禁止配合 `get_node("路径")`）：

```gdscript
@onready var title_label:Label=%TitleLabel
func _physics_process(_delta:float)->void:
	title_label.text=_format_title()
```

## 常见错误

- 还没确认性能问题，就习惯性给每个 `%` 都加 `@onready`。
- 用 `@onready var label=get_node("Label")` 字符串路径。

## 为什么重要

- `%` 写法短、与 unique 名一致，配错会立刻报错（见 [unique-nodes-no-null-guard.md](unique-nodes-no-null-guard.md)）。
- 非热路径提前缓存只会增加多余字段，收益几乎为零。
