# 🤝 贡献指南

感谢你愿意为「开源宝藏清单」添砖加瓦！无论是推荐新项目、修正描述，还是改进脚本与页面，都非常欢迎。

## 收录标准

- 项目必须在 GitHub 上**公开开源**
- 星标数原则上不少于 **10,000**（特别优秀或极具学习价值的项目可适当放宽）
- 项目仍在积极维护，或具有长期学习价值
- 一句话介绍准确、简洁，说明项目是做什么的
- 不收录纯广告、闭源项目、镜像仓库或已归档项目

## 添加或修改项目

1. Fork 本仓库并创建分支
2. 编辑 [`data/projects.json`](data/projects.json)，在对应分类的 `projects` 数组中添加：

   ```json
   {
     "repo": "owner/repo",
     "desc": "一句话中文介绍"
   }
   ```

3. 校验数据格式：

   ```bash
   python scripts/build.py --validate-only
   ```

4. （可选）本地重新生成 README 与网页：

   ```bash
   # 设置 Token 可避免 GitHub API 限流
   export GITHUB_TOKEN=你的_token
   python scripts/build.py --owner hjh5461
   ```

   如果本地不方便配置 Token，也可以直接提交 PR；PR 合并后 GitHub Actions 会自动抓取星标并重新生成。

5. 提交 Pull Request，并在说明中写清推荐理由。

## 调整分类

- 分类 `id` 只能使用小写字母、数字和短横线，且在文件内唯一
- 每个分类需要包含 `id`、`emoji`、`name`、`tagline`、`projects`
- 同一仓库不要重复收录

## 自动化流程

- **Validate data**：PR 或推送修改 `data/`、`scripts/` 时，自动校验数据格式与脚本语法
- **Update star counts**：每天北京时间 09:23 自动抓取最新星标，重新生成 `README.md` 与 `docs/index.html` 并提交
- 合并后的改动会同步到 [在线页面](https://hjh5461.github.io/open-source-gems/)

## 行为准则

请保持友善、尊重不同观点，共同维护一份高质量的清单。
