#!/usr/bin/env python3
"""Expand the reviewed midterm PoC dataset to at least 60 sourced entities."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = ROOT / "data" / "seed" / "poc" / "midterm-poc-dataset.json"

BASE_ENTITY_IDS = {
    "industry-ai-compute",
    "industry-ai-data-center",
    "industry-large-language-model",
    "product-nvidia-h100-sxm",
    "product-nvidia-h200-sxm",
    "product-amd-instinct-mi300x",
    "technology-cuda",
    "technology-rocm",
    "technology-pytorch",
    "technology-transformer",
}


PRODUCTS = [
    (
        "product-nvidia-a100",
        "NVIDIA A100",
        "NVIDIA",
        "数据中心GPU",
        "https://www.nvidia.com/en-us/data-center/a100/",
        "NVIDIA A100 | NVIDIA",
        "The NVIDIA A100 Tensor Core GPU powers the modern data center by accelerating AI and HPC at every scale.",
        "页面简介",
        "NVIDIA Ampere 架构数据中心 Tensor Core GPU，面向 AI 与 HPC 加速。",
    ),
    (
        "product-nvidia-l40s",
        "NVIDIA L40S",
        "NVIDIA",
        "数据中心GPU",
        "https://www.nvidia.com/en-us/data-center/l40s/",
        "L40S GPU for AI and Graphics Performance | NVIDIA",
        "The NVIDIA L40S GPU is built to power the next generation of data center workloads—from generative AI and large language model (LLM) inference.",
        "页面简介",
        "NVIDIA Ada Lovelace 架构数据中心 GPU，面向生成式 AI、图形渲染与大模型推理。",
    ),
    (
        "product-nvidia-l4",
        "NVIDIA L4",
        "NVIDIA",
        "数据中心GPU",
        "https://www.nvidia.com/en-us/data-center/l4/",
        "L4 Tensor Core GPU for AI & Graphics | NVIDIA",
        "Breakthrough universal accelerator for efficient AI and Graphics, powered by the NVIDIA Ada Lovelace architecture.",
        "页面简介",
        "基于 Ada Lovelace 架构的通用推理与图形加速器。",
    ),
    (
        "product-nvidia-hgx",
        "NVIDIA HGX Platform",
        "NVIDIA",
        "AI服务器平台",
        "https://www.nvidia.com/en-us/data-center/hgx/",
        "NVIDIA HGX Platform | NVIDIA",
        "NVIDIA HGX enables advanced AI and HPC workloads in every data center.",
        "页面简介",
        "面向数据中心 AI 与 HPC 工作负载的多 GPU 服务器参考平台。",
    ),
    (
        "product-nvidia-gb200-nvl72",
        "NVIDIA GB200 NVL72",
        "NVIDIA",
        "机架级AI系统",
        "https://www.nvidia.com/en-us/data-center/gb200-nvl72/",
        "GB200 NVL72 | NVIDIA",
        "The NVIDIA GB200 NVL72 delivers 30X faster real-time large language model (LLM) inference, supercharges AI training, and delivers breakthrough performance.",
        "页面简介",
        "NVIDIA 机架级 AI 系统，面向大规模训练与实时大模型推理。",
    ),
    (
        "product-nvidia-jetson-agx-orin",
        "NVIDIA Jetson AGX Orin",
        "NVIDIA",
        "边缘AI计算",
        "https://www.nvidia.com/en-us/autonomous-machines/embedded-systems/jetson-orin/",
        "Jetson AGX Orin for Next-Gen Robotics | NVIDIA",
        "The NVIDIA Jetson Orin family delivers up to 275 TOPS across seven modules, supporting generative AI, computer vision, and advanced robotics at the edge.",
        "页面简介",
        "面向机器人与边缘生成式 AI 的嵌入式计算平台。",
    ),
    (
        "product-nvidia-rtx-6000-ada",
        "NVIDIA RTX 6000 Ada",
        "NVIDIA",
        "专业工作站GPU",
        "https://www.nvidia.com/en-us/products/workstations/rtx-6000/",
        "RTX 6000 Ada Generation Graphics Card | NVIDIA",
        "The NVIDIA RTX 6000 Ada Generation delivers the features, capabilities, and performance to meet the challenges of today’s professional workflows.",
        "页面简介",
        "面向专业可视化、仿真与本地 AI 工作负载的 RTX Ada 工作站 GPU。",
    ),
    (
        "product-nvidia-dgx-b200",
        "NVIDIA DGX B200",
        "NVIDIA",
        "AI服务器",
        "https://www.nvidia.com/en-us/data-center/dgx-b200/",
        "DGX B200: The Foundation for Your AI Factory | NVIDIA",
        "NVIDIA DGX B200 is an unified AI platform for develop-to-deploy pipelines for businesses of any size at any stage in their AI journey.",
        "页面简介",
        "面向企业 AI 开发与部署的一体化服务器系统。",
    ),
    (
        "product-amd-instinct-mi325x",
        "AMD Instinct MI325X",
        "AMD",
        "数据中心GPU加速器",
        "https://www.amd.com/en/products/accelerators/instinct/mi300/mi325x.html",
        "AMD Instinct™ MI325X Accelerators | AMD",
        "AMD Instinct™ MI325X GPU accelerators set new AI performance standards, delivering incredible performance and efficiency for training and inference.",
        "页面简介",
        "AMD Instinct 数据中心 GPU 加速器，面向 AI 训练与推理。",
    ),
    (
        "product-amd-instinct-mi350x",
        "AMD Instinct MI350X",
        "AMD",
        "数据中心GPU加速器",
        "https://www.amd.com/en/products/accelerators/instinct/mi350/mi350x.html",
        "AMD Instinct™ MI350X GPUs | AMD",
        "Built on the 4th Gen AMD CDNA™ architecture, AMD Instinct™ MI350X GPUs deliver leadership AI and HPC performance for data center infrastructures with 288GB HBM3E memory, 8TB/s bandwidth, and expanded MXFP6 and MXFP4 datatype support.",
        "页面简介",
        "基于 CDNA 4 架构的数据中心 GPU，公开页面列出 288 GB HBM3E 与 8 TB/s 带宽。",
    ),
    (
        "product-amd-radeon-pro-w7900",
        "AMD Radeon PRO W7900",
        "AMD",
        "专业工作站GPU",
        "https://www.amd.com/en/products/graphics/workstations/radeon-pro/w7900.html",
        "AMD Radeon™ PRO W7900 Professional Graphics | AMD",
        "Create, Visualize, Inspire. Designed for extreme workloads with 48GB GDDR6 Memory, 3x DisplayPort™ 2.1, and AMD Radiance Display™ Engine -a revolution of light, color, and detail with 12-bit HDR.",
        "页面简介",
        "面向专业图形与工作站负载的 AMD Radeon PRO GPU，公开页面列出 48 GB GDDR6。",
    ),
    (
        "product-aws-trainium",
        "AWS Trainium",
        "Amazon Web Services",
        "云AI训练芯片",
        "https://aws.amazon.com/ai/machine-learning/trainium/",
        "AI Accelerator - AWS Trainium - AWS",
        "Learn about AWS Trainium an ML accelerator presented by AWS.",
        "页面简介",
        "AWS 面向机器学习训练的云端加速器系列。",
    ),
    (
        "product-aws-inferentia",
        "AWS Inferentia",
        "Amazon Web Services",
        "云AI推理芯片",
        "https://aws.amazon.com/ai/machine-learning/inferentia/",
        "AI Chip - Amazon Inferentia - AWS",
        "Learn about AWS Inferentia an ML chip presented by AWS.",
        "页面简介",
        "AWS 面向机器学习推理的云端加速芯片系列。",
    ),
    (
        "product-groq-ai-platform",
        "Groq AI Inference Platform",
        "Groq",
        "AI推理平台",
        "https://groq.com/",
        "Groq is the premier neocloud for fast inference",
        "Groq is the premier neocloud for fast inference. One fully integrated platform for infrastructure, inference, and control.",
        "页面简介",
        "面向低延迟模型推理的一体化云与推理基础设施平台。",
    ),
    (
        "product-cerebras-wse3",
        "Cerebras WSE-3",
        "Cerebras",
        "晶圆级AI芯片",
        "https://www.cerebras.ai/chip",
        "Cerebras WSE-3 Turbo | Wafer-Scale AI Chip",
        "Explore the Cerebras WSE-3 Turbo, a wafer-scale AI chip with 4 trillion transistors and 900,000 AI cores for high-speed inference and training.",
        "页面简介",
        "Cerebras 晶圆级 AI 芯片，公开页面列明面向高速训练与推理。",
    ),
    (
        "product-nvidia-grace-hopper",
        "NVIDIA Grace Hopper Superchip",
        "NVIDIA",
        "CPU-GPU超级芯片",
        "https://www.nvidia.com/en-us/data-center/grace-hopper-superchip/",
        "NVIDIA Grace Hopper Superchip | NVIDIA",
        "A breakthrough accelerated CPU designed from the ground up for giant-scale AI and HPC applications.",
        "页面简介",
        "面向超大规模 AI 与 HPC 的 CPU-GPU 超级芯片平台。",
    ),
    (
        "product-nvidia-grace-cpu",
        "NVIDIA Grace CPU",
        "NVIDIA",
        "数据中心CPU",
        "https://www.nvidia.com/en-us/data-center/grace-cpu/",
        "NVIDIA Grace CPU and Arm Architecture | NVIDIA",
        "The world’s first CPU for servers, purpose built for terabyte-scale accelerated computing.",
        "页面简介",
        "面向 TB 级加速计算的 Arm 架构服务器 CPU。",
    ),
    (
        "product-aws-ec2-trn2",
        "Amazon EC2 Trn2",
        "Amazon Web Services",
        "云AI计算实例",
        "https://aws.amazon.com/ec2/instance-types/trn2/",
        "Gen AI Compute Instance - Amazon EC2 Trn2 Instances - AWS",
        "Amazon EC2 Trn2 instances are the most powerful EC2 compute for training and deploying models with hundreds of billions to trillion+ parameters.",
        "页面简介",
        "基于 Trainium2 的 Amazon EC2 训练与部署实例系列。",
    ),
    (
        "product-azure-nd-h100-v5",
        "Azure ND H100 v5",
        "Microsoft Azure",
        "云GPU虚拟机",
        "https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/gpu-accelerated/ndh100v5-series",
        "ND-H100-v5 size series - Azure Virtual Machines",
        "Information on and specifications of the ND-H100-v5-series sizes",
        "页面标题",
        "Azure 面向高性能 AI 训练与 HPC 的 H100 GPU 虚拟机规格系列。",
    ),
    (
        "product-hailo-8",
        "Hailo-8",
        "Hailo",
        "边缘AI加速器",
        "https://hailo.ai/products/ai-accelerators/hailo-8-ai-accelerator/",
        "AI Accelerator Hailo-8 For Edge Devices | Fully Integrated Memory",
        "The Hailo-8 AI Accelerator with 26 TOPS hardware, surpasses other NPUs for machine learning. No DRAM dependency with fully integrated memory.",
        "页面简介",
        "面向边缘设备的高能效 AI 加速器，公开页面列出 26 TOPS。",
    ),
]


TECHNOLOGIES = [
    ("technology-tensorrt", "NVIDIA TensorRT", "推理优化SDK", "https://docs.nvidia.com/deeplearning/tensorrt/latest/index.html", "NVIDIA TensorRT Documentation", "NVIDIA TensorRT Documentation", "页面标题", "NVIDIA GPU 深度学习推理优化与运行时 SDK。"),
    ("technology-tensorrt-llm", "TensorRT-LLM", "大模型推理框架", "https://docs.nvidia.com/tensorrt-llm/index.html", "NVIDIA TensorRT-LLM - NVIDIA Docs", "NVIDIA TensorRT-LLM provides an easy-to-use Python API to define Large Language Models (LLMs) and build TensorRT engines that contain state-of-the-art optimizations to perform inference efficiently on NVIDIA GPUs.", "页面简介", "用于构建和运行 NVIDIA GPU 大模型推理引擎的优化框架。"),
    ("technology-triton-inference-server", "NVIDIA Triton Inference Server", "推理服务框架", "https://docs.nvidia.com/deeplearning/triton-inference-server/user-guide/docs/index.html", "NVIDIA Triton Inference Server", "NVIDIA Triton Inference Server", "页面标题", "支持多框架模型部署的开源推理服务软件。"),
    ("technology-nccl", "NCCL", "GPU集合通信库", "https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/index.html", "NVIDIA Collective Communication Library Documentation", "NVIDIA Collective Communication Library (NCCL) Documentation", "页面标题", "NVIDIA GPU 多卡与多节点集合通信库。"),
    ("technology-cudnn", "cuDNN", "深度学习加速库", "https://docs.nvidia.com/cudnn/overview", "NVIDIA cuDNN", "GPU-accelerated building blocks for deep learning.", "页面简介", "面向深度神经网络的 GPU 加速基础算子库。"),
    ("technology-nvidia-nim", "NVIDIA NIM", "模型微服务", "https://docs.nvidia.com/nim/index.html", "NVIDIA NIM - NVIDIA Docs", "Part of NVIDIA AI Enterprise, NVIDIA NIM microservices are a set of easy-to-use microservices for accelerating the deployment of foundation models on any cloud or data center and helps keep your data secure.", "页面简介", "用于部署基础模型的 NVIDIA AI Enterprise 微服务集合。"),
    ("technology-nvidia-nemo", "NVIDIA NeMo Framework", "模型训练与定制框架", "https://docs.nvidia.com/nemo-framework/user-guide/latest/overview.html", "NVIDIA NeMo Framework User Guide", "Overview — NVIDIA NeMo Framework User Guide", "页面标题", "NVIDIA 面向大模型训练、定制与部署的框架文档。"),
    ("technology-nvidia-dali", "NVIDIA DALI", "数据预处理库", "https://docs.nvidia.com/deeplearning/dali/user-guide/docs/index.html", "NVIDIA DALI Documentation", "NVIDIA DALI Documentation", "页面标题", "GPU 加速的数据加载与数据预处理库。"),
    ("technology-rapids-cudf", "RAPIDS cuDF", "GPU数据处理", "https://docs.nvidia.com/cudf/latest/", "NVIDIA cuDF Documentation", "NVIDIA cuDF Documentation", "页面标题", "RAPIDS 中面向 GPU 的 DataFrame 数据处理库。"),
    ("technology-nvlink", "NVLink", "GPU高速互连", "https://www.nvidia.com/en-us/data-center/nvlink/", "NVLink & NVLink Switch: Fastest HPC Data Center Platform", "Combination of NVLink & NVLink Switch provides unparalleled performance and enable to efficiently scale AI performance.", "页面简介", "NVIDIA GPU 与 GPU 间的高速互连及交换技术。"),
    ("technology-infiniband", "InfiniBand", "HPC网络互连", "https://infinibandta.org/", "InfiniBand Trade Association", "The InfiniBand Trade Association is chartered with maintaining and furthering the InfiniBand and the RoCE specifications.", "页面简介", "面向 HPC、AI 与云数据中心的高带宽低时延网络互连标准。"),
    ("technology-roce", "RoCE", "以太网RDMA", "https://infinibandta.org/", "InfiniBand Trade Association", "The InfiniBand Trade Association is chartered with maintaining and furthering the InfiniBand and the RoCE specifications.", "规格范围说明", "在融合以太网上提供 RDMA 语义的数据中心网络技术。"),
    ("technology-hbm3e", "HBM3E", "高带宽内存", "https://www.micron.com/products/memory/hbm/hbm3e", "HBM3E | Micron Technology Inc.", "Micron HBM3E memory is advancing the rate of AI innovation and is designed to keep data flowing though the most demanding data center workloads.", "页面简介", "面向高带宽 AI 与数据中心负载的新一代 HBM 内存。"),
    ("technology-ualink", "UALink", "加速器互连标准", "https://ualinkconsortium.org/", "UALink Consortium", "UALink Consortium", "页面标题", "面向加速器之间高带宽低延迟通信的开放行业互连规范。"),
    ("technology-ultra-ethernet", "Ultra Ethernet", "AI集群网络", "https://ultraethernet.org/", "Ultra Ethernet Consortium", "Delivering an Ethernet based open, interoperable, high performance, full-communications stack architecture to meet the growing network demands of AI & HPC at scale.", "页面简介", "面向大规模 AI 与 HPC 集群的开放以太网通信栈。"),
    ("technology-cxl", "Compute Express Link", "CPU内存互连", "https://computeexpresslink.org/", "Homepage - Compute Express Link", "The CXL 4.0 Specification increases the bandwidth from 64GTs to 128GTs, adds support for bundled ports, and enhances memory RAS features.", "页面简介", "面向 CPU、加速器与内存扩展的高速缓存一致性互连标准。"),
    ("technology-jax", "JAX", "数组计算与自动微分", "https://docs.jax.dev/en/latest/", "JAX: High performance array computing", "JAX: High performance array computing — JAX documentation", "页面标题", "支持自动微分、向量化与硬件加速的 Python 数组计算框架。"),
    ("technology-tensorflow", "TensorFlow", "机器学习框架", "https://pypi.org/project/tensorflow/", "tensorflow · PyPI", "TensorFlow is an open source machine learning framework for everyone.", "项目简介", "Google 主导的开源机器学习与数值计算框架。"),
    ("technology-vllm", "vLLM", "大模型推理服务", "https://docs.vllm.ai/en/latest/", "vLLM", "A high-throughput and memory-efficient inference and serving engine for LLMs", "项目简介", "面向大语言模型的高吞吐、显存高效推理与服务引擎。"),
    ("technology-sglang", "SGLang", "大模型服务框架", "https://docs.sglang.io/", "Welcome to SGLang", "High-performance serving framework for large language and multimodal models.", "页面简介", "面向大语言与多模态模型的高性能服务框架。"),
    ("technology-deepspeed", "DeepSpeed", "分布式训练优化", "https://www.deepspeed.ai/", "Latest News - DeepSpeed", "DeepSpeed is a deep learning optimization library that makes distributed training easy, efficient, and effective.", "页面简介", "面向大规模分布式训练的深度学习优化库。"),
    ("technology-megatron-core", "Megatron Core", "大模型训练框架", "https://docs.nvidia.com/megatron-core/developer-guide/latest/index.html", "Megatron Core User Guide", "Megatron Core User Guide — Megatron Core", "页面标题", "面向大规模 Transformer 模型训练的 NVIDIA 核心组件。"),
    ("technology-ray", "Ray", "分布式计算框架", "https://docs.ray.io/en/latest/", "Welcome to Ray!", "Welcome to Ray! — Ray 2.60.1", "页面标题", "用于扩展 Python 与 AI 工作负载的分布式计算框架。"),
    ("technology-kubernetes", "Kubernetes", "容器编排平台", "https://kubernetes.io/docs/home/", "Kubernetes Documentation | Kubernetes", "Kubernetes is an open source container orchestration engine for automating deployment, scaling, and management of containerized applications.", "页面简介", "用于容器化应用自动化部署、扩缩容和管理的开源编排平台。"),
    ("technology-huggingface-transformers", "Hugging Face Transformers", "模型开发库", "https://pypi.org/project/transformers/", "transformers · PyPI", "Transformers: the model-definition framework for state-of-the-art machine learning models in text, vision, audio, and multimodal models, for both inference and training.", "项目简介", "覆盖文本、视觉、音频和多模态模型的机器学习模型开发库。"),
    ("technology-peft", "PEFT", "参数高效微调", "https://pypi.org/project/peft/", "peft · PyPI", "Parameter-Efficient Fine-Tuning (PEFT)", "项目简介", "面向预训练模型的参数高效微调方法库。"),
    ("technology-openvino", "OpenVINO", "推理优化工具套件", "https://docs.openvino.ai/2025/index.html", "OpenVINO documentation", "OpenVINO 2025.4 — OpenVINO™ documentation", "页面标题", "Intel 提供的模型优化与跨硬件推理部署工具套件。"),
    ("technology-hip", "HIP", "GPU异构编程接口", "https://rocm.docs.amd.com/projects/HIP/en/latest/", "HIP documentation", "HIP documentation and programming guide.", "页面简介", "ROCm 中面向 GPU 异构计算的 C++ 编程接口。"),
    ("technology-miopen", "MIOpen", "AMD深度学习算子库", "https://rocm.docs.amd.com/projects/MIOpen/en/latest/", "MIOpen documentation", "MIOpen documentation", "页面标题", "ROCm 面向深度学习算子的优化库。"),
    ("technology-pytorch-fsdp", "PyTorch FSDP", "分布式训练", "https://docs.pytorch.org/docs/stable/fsdp.html", "PyTorch FullyShardedDataParallel", "PyTorch FullyShardedDataParallel documentation", "页面标题", "PyTorch 的参数分片数据并行训练能力。"),
]


def main() -> None:
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    captured_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    base_entities = [
        item for item in dataset["entities"] if item["entity_id"] in BASE_ENTITY_IDS
    ]
    base_evidence = [
        item for item in dataset["evidence"] if item["entity_id"] in BASE_ENTITY_IDS
    ]
    base_source_ids = {item["source_id"] for item in base_evidence}
    base_sources = [
        item for item in dataset["sources"] if item["source_id"] in base_source_ids
    ]
    dataset["entities"] = list(base_entities)
    dataset["sources"] = list(base_sources)
    dataset["evidence"] = list(base_evidence)
    existing_entities = {item["entity_id"]: item for item in base_entities}
    existing_sources = {item["source_id"]: item for item in base_sources}
    existing_evidence = {item["evidence_id"]: item for item in base_evidence}

    for (
        entity_id,
        name,
        publisher,
        category,
        url,
        source_title,
        quote,
        locator,
        description,
    ) in PRODUCTS:
        source_id = "source-" + entity_id
        evidence_id = "evidence-" + entity_id
        short_names = [
            value
            for value in (name.replace("NVIDIA ", ""), name.replace("AMD ", ""))
            if value != name
        ]
        existing_entities[entity_id] = {
            "entity_id": entity_id,
            "entity_type": "product",
            "name": name,
            "normalized_name": name.casefold(),
            "aliases": list(dict.fromkeys(short_names)),
            "category": category,
            "description": description,
            "attributes": [],
            "status": "pending_review",
            "version": 1,
            "created_at": captured_at,
            "updated_at": captured_at,
        }
        existing_sources[source_id] = {
            "source_id": source_id,
            "title": source_title,
            "publisher": publisher,
            "url": url,
            "source_type": "vendor_page",
            "published_at": None,
            "accessed_at": captured_at,
            "source_version": "accessed-2026-11-28",
            "notes": "Official product page; title and overview excerpt captured for traceability.",
        }
        existing_evidence[evidence_id] = {
            "evidence_id": evidence_id,
            "source_id": source_id,
            "entity_id": entity_id,
            "attribute_id": None,
            "locator": locator,
            "quote": quote,
            "captured_at": captured_at,
            "source_version": "accessed-2026-11-28",
            "notes": None,
        }

    for (
        entity_id,
        name,
        category,
        url,
        source_title,
        quote,
        locator,
        description,
    ) in TECHNOLOGIES:
        source_id = "source-" + entity_id
        evidence_id = "evidence-" + entity_id
        existing_entities[entity_id] = {
            "entity_id": entity_id,
            "entity_type": "technology",
            "name": name,
            "normalized_name": name.casefold(),
            "aliases": [],
            "category": category,
            "description": description,
            "attributes": [],
            "status": "pending_review",
            "version": 1,
            "created_at": captured_at,
            "updated_at": captured_at,
        }
        existing_sources[source_id] = {
            "source_id": source_id,
            "title": source_title,
            "publisher": "Official project or standards documentation",
            "url": url,
            "source_type": "official_doc",
            "published_at": None,
            "accessed_at": captured_at,
            "source_version": "accessed-2026-11-28",
            "notes": "Official documentation page; title and overview excerpt captured for traceability.",
        }
        existing_evidence[evidence_id] = {
            "evidence_id": evidence_id,
            "source_id": source_id,
            "entity_id": entity_id,
            "attribute_id": None,
            "locator": locator,
            "quote": quote,
            "captured_at": captured_at,
            "source_version": "accessed-2026-11-28",
            "notes": None,
        }

    ordered_entity_ids = list(dict.fromkeys(
        [item["entity_id"] for item in dataset["entities"]]
        + [item[0] for item in PRODUCTS]
        + [item[0] for item in TECHNOLOGIES]
    ))
    ordered_source_ids = list(dict.fromkeys(
        [item["source_id"] for item in dataset["sources"]]
        + [source["source_id"] for source in existing_sources.values()]
    ))
    ordered_evidence_ids = list(dict.fromkeys(
        [item["evidence_id"] for item in dataset["evidence"]]
        + [evidence["evidence_id"] for evidence in existing_evidence.values()]
    ))

    dataset["entities"] = [existing_entities[item] for item in ordered_entity_ids]
    dataset["sources"] = [existing_sources[item] for item in ordered_source_ids]
    dataset["evidence"] = [existing_evidence[item] for item in ordered_evidence_ids]
    DATASET_PATH.write_text(
        json.dumps(dataset, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {len(dataset['entities'])} entities, "
        f"{len(dataset['sources'])} sources, {len(dataset['evidence'])} evidence records"
    )


if __name__ == "__main__":
    main()
