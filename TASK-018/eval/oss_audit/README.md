# External Skill evaluation inputs

These files are fixed, unmodified upstream Skill inputs for TASK-018 Batch 4.
They are used only in isolated evaluation prompts and are not installed into
the production knowledge base or production Skill library.

## Anthropic competitive-analysis

- Repository: `anthropics/financial-services`
- Commit: `18162e3e891fc005e5e44523e392e73a1a202da8`
- File: `plugins/vertical-plugins/financial-analysis/skills/competitive-analysis/SKILL.md`
- License: Apache-2.0 (`LICENSE-Anthropic-financial-services.txt`)
- Size: 11,478 bytes
- Characters: 11,305
- SHA-256: `65c6e2a68ba67660076e1f5b7d3602f71b3e97d3cdc1f2a6b03c12c05c24f1f9`

## NVIDIA perf-analysis

- Repository: `NVIDIA/TensorRT-LLM`
- Commit: `dd6025c101a451707f95c70f4a6054cf6ff01b64`
- File: `.claude/skills/perf-analysis/SKILL.md`
- License: Apache-2.0 (`LICENSE-NVIDIA-TensorRT-LLM.txt`)
- Size: 6,640 bytes
- Characters: 6,636
- SHA-256: `87e190561a6cc1b83ce5a400f0ce744d024593632533e4bbe26fe737902c051f`

The evaluation runner must deliver the complete file text. Any character or
byte truncation, or a delivered SHA-256 mismatch, is an acceptance failure.
