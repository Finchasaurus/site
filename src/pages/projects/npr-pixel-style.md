# Rendering 3D Scenes in an NPR Pixelated Style

## Motivation

My goal was to transform standard 3D models into purposeful, stylized art. The vision was to bridge the gap between traditional renders and intentional, handcrafted aesthetics.

| Original 3D Model | Stylized Goal |
|---|---|
| ![Original 3D model](/assets/npr-pixel-style/motivation-original.png) | ![Stylized goal silhouette](/assets/npr-pixel-style/motivation-goal.png) |

## The Problem

Lowering resolution alone is insufficient. Standard downscaling introduces significant artifacts:

- **Blurry edges:** caused by default bilinear filtering.
- **Color bloat:** unwanted gradients and "too many colors."
- **Illegibility:** visuals become muddy and hard to interpret.

![Good example of pixel art](/assets/npr-pixel-style/problem-good-pixel-art.png)
*Example: good pixel art.*

![Naive lowered resolution](/assets/npr-pixel-style/problem-naive-downscale.png)
*Example: naively lowered resolution.*

## High-Level Approach

Converting a 3D render into pixel art takes three steps:

1. **Resolution quantization:** reduces pixel density while preserving sharp edges via nearest-neighbor filtering.
2. **Color palette quantization:** maps colors to a restricted artistic palette using CIELAB comparisons.
3. **Outline pass:** applies a procedural border to define shapes and separate subjects from backgrounds.

## Step 1: Resolution Quantization

GPU upscaling typically destroys sharp pixel art grids. The solution is a two-step process that avoids interpolation:

1. Render to a low-resolution framebuffer.
2. Upscale using nearest-neighbor filtering.

**Result:** sharp, grid-aligned pixels. Nearest-neighbor filtering maintains the intended 1:1 pixel grid.

| Bilinear (blurry) | Quantized (sharp) |
|---|---|
| ![Bilinear upscaling](/assets/npr-pixel-style/resolution-bilinear.png) | ![Nearest-neighbor upscaling](/assets/npr-pixel-style/resolution-quantized.png) |

## Step 2: Palette Quantization

Modern lighting produces continuous colors, but pixel art requires a restricted, cohesive palette.

The quantization process:

1. Convert the color to CIELAB space.
2. Compare it to the defined palette.
3. Select the closest match.

The algorithm minimizes perceptual difference by mapping every pixel to the nearest artistic color in the palette.

![Palette used](/assets/npr-pixel-style/palette.png)

| Original rendering | Quantized result |
|---|---|
| ![Original rendering](/assets/npr-pixel-style/palette-original.png) | ![Palette-quantized result](/assets/npr-pixel-style/palette-quantized.png) |

## Step 3: Pixel-Perfect Outlines

At low resolution, details are harder to make out, so outlines are a useful tool.

Edges are detected using:

- Differences in depth
- Differences in normals

This produces:

- Silhouette edges
- Sharp feature outlines

| Depth | Normals |
|---|---|
| ![Depth buffer](/assets/npr-pixel-style/outline-depth.png) | ![Normals buffer](/assets/npr-pixel-style/outline-normals.png) |

| Outline silhouette | Depth and normal edges | Final outline |
|---|---|---|
| ![Outline silhouette](/assets/npr-pixel-style/outline-silhouette.png) | ![Depth and normal edges](/assets/npr-pixel-style/outline-edges.png) | ![Final outline](/assets/npr-pixel-style/outline-final.png) |

## Visual Demos

![Demo 1](/assets/npr-pixel-style/demo-1.png)
![Demo 2](/assets/npr-pixel-style/demo-2.png)
![Demo 3](/assets/npr-pixel-style/demo-3.png)
![Demo 4](/assets/npr-pixel-style/demo-4.png)
![Demo 5](/assets/npr-pixel-style/demo-5.png)
![Demo 6](/assets/npr-pixel-style/demo-6.png)