# Quick Start
```
# 准备 samples.csv 文件
$ choppy samples choppy_migration_test/wxs_somatic_gatk_hg38_instant > samples.csv
# 准备无默认参数的 samples.csv 文件
$ choppy samples --no-default choppy_migration_test/wxs_somatic_gatk_hg38_instant > samples.csv

# 提交任务
$ choppy batch choppy_migration_test/wxs_somatic_gatk_hg38_instant samples.csv -p Your_project_name -l Your_label

# 查询任务运行状况
$ choppy query -L Your_label | grep "status"

# 查询失败任务
$ choppy search -s Failed -p Your_project_name -u Your_name --short-format
```

# WXS/WGS Tumor-only & Tumor-Normal Somatic GATK Pipeline (GRCh38)

本流程基于 Cromwell + WDL，使用 `GRCh38.d1.vd1.fa`。配对和 tumor-only 均可用于 WES 或 WGS。

## 样本输入

每行必须提供 tumor 双端 FASTQ 和样本 ID。下例只展示样本列，其余参数沿用生成的 CSV 模板。

```csv
tumor_fastq1,tumor_fastq2,tumor_sample_id,normal_fastq1,normal_fastq2,normal_sample_id
T1_R1.fq.gz,T1_R2.fq.gz,T1,,,
T2_R1.fq.gz,T2_R2.fq.gz,T2,N2_R1.fq.gz,N2_R2.fq.gz,N2
```

- 第一行样本为 tumor-only。三个 normal 字段默认留空，直接提交 Cromwell JSON 时也可省略这三个键。请勿填入空格、NA 或字符串 null。
- 第二行样本为配对模式。normal 三项须同时填写，两个样本 ID 须不同。部分填写或 ID 相同时，tumor 的 fastp 任务会在处理 reads 前报错。
- tumor-only 跳过 normal 预处理、pileup 和 Qualimap。Mutect2 只读取 tumor BAM，CalculateContamination 只读取 tumor pileup。过滤、注释和 tumor 质控照常执行。

当前使用 gnomAD germline resource，未配置正常样本面板（PoN）。[GATK Mutect2 文档](https://gatk.broadinstitute.org/hc/en-us/articles/4404604796187-Mutect2)建议 tumor-only 使用 PoN 和 germline resource。缺少配对正常样本时，PASS 候选仍可能包含胚系变异或技术伪影。

## 主要流程

1. `fastp`：对 tumor/normal 双端 FASTQ 做接头和低质量序列过滤，并输出 HTML/JSON QC 报告。
2. `FastQC`：对过滤后的 FASTQ 做基础质量评估。
3. `BWA MEM + samtools`：比对到 `GRCh38.d1.vd1.fa`，生成排序 BAM 和索引。
4. `MarkDuplicatesSpark`：标记重复 reads，并输出 metrics。
5. `BaseRecalibratorSpark / ApplyBQSRSpark`：使用 dbSNP 和 Mills indel known-sites 做 BQSR。
6. `Mutect2`：按样本输入进行配对或 tumor-only 检测，并使用 germline resource 和 F1R2 统计。
7. `GetPileupSummaries / CalculateContamination`：估计污染比例，并在 `FilterMutectCalls` 中使用。
8. `FilterMutectCalls`：使用 Mutect2 stats、污染估计和 read orientation model 过滤候选突变。
9. `ANNOVAR`：对 PASS VCF 做 hg38 注释。
10. `Qualimap`：对最终 recalibrated BAM 做 BAM QC。

## 关键文件

- `workflow.wdl`：主 workflow，组织 tumor/normal 分支和后续体细胞突变分析。
- `tasks/`：各分析步骤的 WDL task。
- `defaults`：默认参数，包括 GRCh38 参考资源、Docker 镜像和云资源规格。
- `inputs`：Choppy/Cromwell 输入模板。
- `GRCH38_filelist.txt`：当前可用的 GRCh38 参考文件清单。
- `MIGRATION_OPTIMIZATION_LOG.md`：本次迁移和优化操作记录。

## 参考资源要求

当前流程按 `GRCh38.d1.vd1.fa` 设计。所有资源必须和该参考保持一致，包括：

- FASTA 及 BWA/GATK 索引文件。
- dbSNP known-sites：`dbsnp_146.hg38.vcf`。
- Mills and 1000G indel known-sites：`Mills_and_1000G_gold_standard.indels.hg38.vcf`。
- Mutect2 germline resource：`af-only-gnomad.hg38.vcf.gz`。
- GetPileupSummaries common variants：`small_exac_common_3.hg38.vcf.gz`。
- WES BED 文件。
- ANNOVAR `humandb` 中的 hg38 数据库。

## WES 与 WGS 模式

- WGS：`bed_file` 为空，GATK 步骤不加 capture BED 限制。
- WES：`bed_file` 指向捕获区域 BED，BQSR、ApplyBQSR、Mutect2、GetPileupSummaries 和 Qualimap 会使用该区域。
- `interval_padding` 用于扩展 BED 区域边界，默认值为 `100`。

## 主要输出

- `*.sorted.bam`：BWA 比对并排序后的 BAM。
- `*.dedup.bam`：标记重复后的 BAM。
- `*.recal.bam`：BQSR 后的 BAM。
- `*.mutect2.vcf.gz`：Mutect2 原始候选突变。
- `*.filtered.vcf.gz`：FilterMutectCalls 输出，保留所有位点及 FILTER 标记。
- `*.pass.vcf.gz`：只包含 PASS 位点的最终 VCF。
- `*.filteringStats.tsv`：FilterMutectCalls 过滤统计。
- `*.read-orientation-model.tar.gz`：read orientation model。
- `*.contamination.table` 和 `*.segments.table`：污染估计结果。
- `*.hg38_multianno.vcf` 和 `*.hg38_multianno.txt`：ANNOVAR 注释结果。
- `*.qualimap_results.tar.gz`：Qualimap BAM QC 报告。
