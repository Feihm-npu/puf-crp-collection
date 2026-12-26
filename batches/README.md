# batches/

每个交付批次一个子目录，目录名等于 `batch_id`（如 `20261215-E1-01`）。格式见 docs/data_format.md，
交付流程见仓库根目录 README.md 的"Git 交付流程"。批次提交后不再修改；更正以新批次交付并在 metadata 中写 `supersedes`。
