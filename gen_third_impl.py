# -*- coding: utf-8 -*-
"""让外部 AI 只读 SPEC.md、盲写一份独立实现（不看参考实现、不看语料期望）。
密钥只在内存使用，不打印、不落盘。
用法：python gen_third_impl.py            # 生成 third_party/impl_deepseek.py
"""
import os, sys, json, re, requests

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "SPEC.md")
KEY_FILE = os.environ.get("LLM_KEY_FILE", "llm_key.txt")
OUT_DIR = os.path.join(HERE, "third_party")
OUT = os.path.join(OUT_DIR, "impl_deepseek.py")
API = "https://api.siliconflow.cn/v1/chat/completions"
MODEL = "deepseek-ai/DeepSeek-V3"

PROMPT = """你是独立实现者。下面是一份规范（claimgate v0.2.0）。请**只依据这份规范**写出一个单文件 Python 3 实现，不要参考任何已有代码（你也看不到）。

硬性要求：
1. 单文件，只用标准库，Python 3.10+
2. 命令行：`python impl.py check <claims.json> --seal <out.json>`
3. 退出码严格按规范 §5
4. 封条按规范 §6
5. 严格逐字使用规范里列出的理由码字符串，不要自创、不要改写大小写或用下划线替换连字符
6. 证据文件读取必须严格 UTF-8，路径必须限制在证据目录内
7. 不要求实现 §7 的语料摘要算法（那属于语料工具，不属于判定器）

规范如下（三个反引号之间为原文）：
```markdown
{spec}
```

只输出代码，不要任何解释文字，不要 markdown 代码围栏。第一行必须是 `#!/usr/bin/env python3`。
"""


def main():
    spec = open(SPEC, encoding="utf-8").read()
    key = open(KEY_FILE, encoding="utf-8").read().strip()
    body = {"model": MODEL, "temperature": 0.2, "max_tokens": 8192,
            "messages": [{"role": "user", "content": PROMPT.replace("{spec}", spec)}]}
    r = requests.post(API, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                      json=body, timeout=300)
    r.raise_for_status()
    txt = r.json()["choices"][0]["message"]["content"]
    txt = re.sub(r"^```[a-zA-Z]*\n", "", txt.strip())
    txt = re.sub(r"\n```$", "", txt)
    os.makedirs(OUT_DIR, exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(txt)
    usage = r.json().get("usage", {})
    print(f"已写入 {OUT}（{len(txt)} 字符，tokens {usage.get('total_tokens')}）")
    print("首行：" + txt.splitlines()[0][:60])
    return 0


if __name__ == "__main__":
    sys.exit(main())
