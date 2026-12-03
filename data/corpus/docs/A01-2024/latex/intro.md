# I Introduction

High-performance heterogeneous computing architectures have increasingly deployed accelerators such as GPUs. In recent years, the Top500 List [1] has been dominated by supercomputers leveraging GPU accelerators to achieve higher performance and efficiency. This paradigm shift offers unprecedented computational power, but it also brings forth challenges in efficiently managing data movement across diverse computing resources, as each connected device typically has its own distinct memory space. In this context, the efficient movement of data is paramount to achieving high performance, as redundant data transfers introduce overheads in terms of execution time and energy.

OpenMP is a portable parallel programming model that has been primarily used for easily parallelizing serial code. Over the past few years, it has been increasingly used to offload computations to accelerators. The implicit data-mapping rules that apply by default in OpenMP offload applications often lead to redundant data transfers. To address these challenges, programmers are required to explicitly define data mappings between the host (CPU) and connected accelerator devices (typically GPUs) using OpenMP’s target data and target update constructs. Given that inefficient data transfer can dominate execution time, reducing data transfer while maintaining correctness stands out as a paramount optimization goal for developers. However, the complexity of the OpenMP specifications in combination with the necessity to reason about data flow across multiple memory spaces for each variable make this a nontrivial and time-consuming task.

In this work, we present static data-flow analysis techniques that include interprocedural and context-sensitive approaches to identify data dependencies between memory spaces. We introduce OMPDart, a static analysis tool for OpenMP programs designed to automate the data mapping process by modeling data dependencies between host and device regions and inserting data-mapping constructs in the source code to resolve them. Our techniques are based on a hybrid code representation that combines an Abstract Syntax Tree (AST) and a Control Flow Graph (CFG). Nine HPC benchmarks are used to evaluate the tool by comparing the performance of the tool-defined mappings against an expert hand-optimized implementation. We show that OMPDart can correctly generate data mappings that perform substantially better than default data mappings and on par with or, in some cases, better than the expert-defined mappings.

In this paper, we make the following contributions:

- Introduced static data-flow analysis techniques for identifying data dependencies between memory spaces.

- Implemented a hybrid AST-CFG representation to perform interprocedural and data-flow analysis to appropriately map data to memory spaces.

- Leveraged the Clang/LLVM toolchain to implement the proposed techniques in a source code transformation tool that enables the automatic generation of OpenMP data mapping directives.

- Experimentally evaluated our tool on nine HPC benchmarks and compared it against expert-defined data mappings, showing competitive performance with the expert implementations and a significant reduction in data transfer over the implicit OpenMP data mapping rules.

- Improved the performance of the OpenMP offload version of LULESH 2.0 in HeCBench by using OMPDart to identify alternative data mappings, resulting in an 85% reduction in data transfer and a 1.6$\times$ speedup over expert-defined mappings on a medium input size.

The remainder of this paper is organized as follows. Section II provides background on OpenMP offloading and static data-flow analysis. Section III provides a motivating example, followed by our proposed approach in Section IV and experimental setup and evaluations in Sections V and VI. We discuss our approach and results in Section VII and conclude the paper with Section IX.
