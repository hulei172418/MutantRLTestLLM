# 基线论文与源码链接

本表列出基线资料及其来源。下方的本地目录仅收录选定源码及配套文件。完整工程、数据集、模型权重和运行环境请从上游获取。

| 基线 | 论文 | 源码或复现资料 | 本地收录范围 |
|---|---|---|---|
| EvoSuite | [EvoSuite Automatic Test Suite Generation for Object-Oriented Software](https://doi.org/10.1145/2025113.2025179) | [EvoSuite](https://github.com/EvoSuite/evosuite) · [Releases](https://github.com/EvoSuite/evosuite/releases) | 1.0.6，另行下载 JAR |
| Randoop | [Feedback-Directed Random Test Generation](https://ieeexplore.ieee.org/abstract/document/4222570) | [Randoop](https://github.com/randoop/randoop) · [v4.3.4](https://github.com/randoop/randoop/releases/tag/v4.3.4) | 4.3.4，另行下载 JAR |
| [A3Test](../sources/A3Test/) | [A3Test: Assertion-Augmented Automated Test Case Generation](https://arxiv.org/abs/2302.10352) | [awsm-research/A3Test](https://github.com/awsm-research/A3Test) · [备用入口](https://github.com/A3Test-TestCaseGeneration/A3Test) | 训练、预测与后处理脚本 |
| [ASTER](../sources/ASTER/) | [ASTER: Natural and Multi-Language Unit Test Generation with LLMs](https://arxiv.org/abs/2409.03093) | [aster-test-generation/aster](https://github.com/aster-test-generation/aster) | 自然度和变异覆盖率分析脚本，未包含完整生成器 |
| [ChatTester](../sources/ChatTester/) | [Evaluating and Improving ChatGPT for Unit Test Generation](https://doi.org/10.1145/3660783) | [FudanSELab/ChatTester](https://github.com/FudanSELab/ChatTester/tree/main) | 生成、编译反馈、Java 分析和覆盖率脚本 |
| [HITS](../sources/HITS/) | [HITS: High-Coverage LLM-Based Unit Test Generation via Method Slicing](https://arxiv.org/abs/2408.11324) | [ChatUniTest](https://github.com/ZJU-ACES-ISE/ChatUniTest) · [Core](https://github.com/ZJU-ACES-ISE/chatunitest-core/tree/513056beadebee0571c0615e3b13bc84bce65179) · [Maven 插件](https://github.com/ZJU-ACES-ISE/chatunitest-maven-plugin/tree/38f152ce9186bc42f2b08b73a07dce8af54b1378) | 第三方实现，保留 Java 源码、提示模板和许可证 |
| IntUT | [Test Intention Guided LLM-Based Unit Test Generation](https://doi.org/10.1109/ICSE55347.2025.00243) | [ICSE 2025 论文页](https://conf.researchr.org/details/icse-2025/icse-2025-research-track/242/Test-Intention-Guided-LLM-based-Unit-Test-Generation) | 未核实到作者公开实现，未收录上游代码 |
| [MuTAP](../sources/MuTAP/) | [Effective Test Generation Using Pre-trained Large Language Models and Mutation Testing](https://arxiv.org/abs/2308.16557) | [ExpertiseModel/MuTAP](https://github.com/ExpertiseModel/MuTAP) | Python 测试生成、变异与评估脚本 |
| [MutGen](../sources/MutGen/) | [Mutation-Guided Unit Test Generation with a Large Language Model](https://arxiv.org/abs/2506.02954) | [Amocy-Wang/MUTGEN](https://github.com/Amocy-Wang/MUTGEN) | 生成、修复、变异反馈、提示模板及实验脚本 |
| [TestCTRL](../sources/TestCTRL/) | [Automated Unit Test Generation via Chain-of-Thought Prompt and Reinforcement Learning from Coverage Feedback](https://doi.org/10.1145/3745765) | [Figshare 复现包](https://doi.org/10.6084/m9.figshare.28235750.v1) | 微调、推理和评估脚本，数据集与模型权重见复现包 |

补充链接：ChatTester 的第三方实现见 [jstzwj/ChatTester](https://github.com/jstzwj/ChatTester) 和 [ZJU-ACES-ISE/ChatTester](https://github.com/ZJU-ACES-ISE/ChatTester)。HITS 的[原匿名制品](https://anonymous.4open.science/r/SlicePromptTest4J-6CF1/)此前无法访问，表中单独列出所用的第三方实现。
