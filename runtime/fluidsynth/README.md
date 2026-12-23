# FluidSynth Windows 运行库

此目录用于放置经过版本与许可核对的 FluidSynth Windows x64 动态库及其依赖项。

至少需要 `libfluidsynth-3.dll`。必须同时放入所选官方二进制发行包要求的依赖 DLL，不能只复制主 DLL。SDL、libsndfile 等是否需要取决于构建配置。

- 官方发布：https://github.com/FluidSynth/fluidsynth/releases
- 官方文档：https://www.fluidsynth.org/documentation/

请将对应发行包的 LICENSE/COPYING、NOTICE 等文件放入发布目录的 `licenses/`，并记录版本、下载来源和 SHA-256。当前源码包不含 DLL 二进制文件。
