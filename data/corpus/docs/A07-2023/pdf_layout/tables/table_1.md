<!-- Table 1: Comparison of our proposed model to other state-of-the art models: Our model is the only model that can perform non-autoregressive sampling, has a set representation, is lightweight, can estimate the likelihood of an existing scene and also allows for arbitrary conditioning on any object parameter. -->

|  | Generative Model | Sampling | Representation | Throughput | Likelihood Estimation | Arbitrary Conditioning |
| --- | --- | --- | --- | --- | --- | --- |
| FastSynth | CNN+VAE | AR | Set+Sequence | Low | No | ✗ |
| SceneFormer | Transformer | AR | Sequence | Low | Yes | ✗ |
| ATISS | Transformer | AR | Set | High | Yes | ✗ |
| Ours | Transformer | NAR/AR | Set | High | Yes | ✓ |
