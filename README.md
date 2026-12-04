# cc-gemfacet-lab · 宝石切磨鉴证台

其他垂类 · 宝石切磨鉴证与证书封存。

- 后端：CherryPy + SQLite  
- 前端：多 HTML 真翻页 + 左侧双栏宝石青紫  
- 端口：**13700**  
- 账号：`dispatcher` / `gemfacet`（写）或 `observer` / `gemfacet`（只读）

## 主链八页

原石入库 → 切向规划 → 粗磨台 → 精琢面 → 净度鉴级 → 克拉复称 → 镶托出证 → 证书封存

## 本地

```powershell
cd claude-workspace\scripts
python _smoke_lab_access.py --dir ..\cc-gemfacet-lab --keep-up
# http://127.0.0.1:13700/login
```
