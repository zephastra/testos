# Payment replay

Use `uv run testos accept examples/payment` from the checkout. Review the local rule and approve the four SQLite scenarios. The example deliberately deduplicates by event ID. Compare fixed.py, which deduplicates by order ID. Run the original printed --run command after fixing payment.py. This is a single-item local exercise with simulated responses, no external payments.

在仓库根目录运行上述命令，审核规则后执行。payment.py 为缺陷示例，fixed.py 为修复对照。修改实现后用同一计划指纹复测。
