<!-- A COMPARATIVE OVERVIEW OF TYPICAL RENDERING PIPELINES. THE RENDERING SPEED IS MEASURED IN FPS FOR EXECUTING THE CORRESPONDING IMPLEMENTATION WITH STATE-OF-THE-ART ACCURACY VS. EFFICIENCY TRADE-OFFS [17], [40], [72], [87] ON THE CHALLENGING UNBOUNDED-360 DATASET [8], USING AN EDGE GPU ORIN NX [76], WITH A RENDERING RESOLUTION OF 1280×720 [51], [88]. THE RENDERING QUALITY AND STORAGE EFFICIENCY ARE CITED FROM THE CORRESPONDING WORKS, WHICH ARE MEASURED BY PEAK SIGNAL-TO-NOISE RATIO (PSNR) AND REQUIRED STORAGE IN MEGABYTES (MB), RESPECTIVELY, ACROSS SEVEN PUBLICLY ACCESSIBLE SCENES FROM THE UNBOUNDED-360 DATASET [8]. THE CG TOOLCHAIN COMPATIBILITY IS ASSESSED BASED ON INTEGRATION SUPPORT IN PREVALENT CG TOOLS [7], [18], [23], [30]. -->

| Dominant Scene Representation | Rendering Technique | Rendering Speed | Rendering Quality | Storage Efficiency | CG Toolchain Compatibility | Representative Works |
| --- | --- | --- | --- | --- | --- | --- |
| Mesh | Rasterization | Very High (≤ 20 FPS on [76]) | Low (≤ 28 PSNR) | Medium (≤ 700 MB) | Very High (✔Unity ✔Blender ✔UE ✔Maya) | [17], [54], [100], [113] |
| MLP | Volume Rendering | Low (≤ 0.2 FPS on [76]) | Very High (≤ 33 PSNR) | Very High (≤ 40 MB) | Low (✔Unity ✘Blender ✘UE ✘Maya) | [67], [99], [104], [105] |
| Low-Rank Decomposed Grid | Volume Rendering | High (≤ 10 FPS on [76]) | Medium (≤ 29 PSNR) | High (≤ 160 MB) | Low (✔Unity ✘Blender ✘UE ✘Maya) | [14], [15], [88], [107] |
| Hash Grid | Volume Rendering | Medium (≤ 1 FPS on [76]) | Medium (≤ 30 PSNR) | High (≤ 110 MB) | High (✔Unity ✔Blender ✔UE ✘Maya) | [9], [43], [72], [78] |
| 3D Gaussian | Splat-Based Rasterization | High (≤ 5 FPS on [76]) | Very High (≤ 32 PSNR) | Medium (≤ 600 MB) | High (✔Unity ✔Blender ✔UE ✘Maya) | [40], [41], [59], [112] |
