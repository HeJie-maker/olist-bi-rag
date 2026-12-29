# -*- coding: utf-8 -*-
"""
可选进阶脚本：为 rag/retriever.py 构建多语言神经网络向量索引（Dense Embeddings）。
运行前需先安装依赖：
  pip install numpy sentence-transformers

运行方式：
  python rag/build_dense_index.py
构建完成后，rag/retriever.py 会自动检测 rag/index/dense_embeddings.npy 并升级为多语言神经向量模式。
"""

import argparse
import json
from pathlib import Path

from retriever import INDEX_DIR, load_all_chunks


def main():
    parser = argparse.ArgumentParser(description="构建多语言神经向量索引")
    parser.add_argument(
        "--model",
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        help="多语言 Embedding 模型名称（默认轻量多语言模型，也可换 BAAI/bge-m3）",
    )
    parser.add_argument("--batch-size", type=int, default=64, help="编码批大小")
    args = parser.parse_args()

    import numpy as np  # type: ignore
    from sentence_transformers import SentenceTransformer  # type: ignore

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    chunks = load_all_chunks()
    texts = [c["text"] for c in chunks]
    print(f"加载知识片段共 {len(texts)} 条，正在加载模型: {args.model} ...")

    model = SentenceTransformer(args.model)
    embeddings = model.encode(
        texts,
        batch_size=args.batch_size,
        show_progress_bar=True,
        normalize_embeddings=True,
    )
    embeddings = np.asarray(embeddings, dtype=np.float32)

    emb_path = INDEX_DIR / "dense_embeddings.npy"
    meta_path = INDEX_DIR / "dense_meta.json"
    np.save(str(emb_path), embeddings)
    meta_path.write_text(
        json.dumps(
            {
                "model_name": args.model,
                "num_chunks": len(texts),
                "dim": int(embeddings.shape[1]),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"神经向量索引构建完成：{emb_path}（维度 {embeddings.shape}）")


if __name__ == "__main__":
    main()
