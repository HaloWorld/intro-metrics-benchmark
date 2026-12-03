# 1 Introduction

Automatic generation of realistic assets enables content creation at a scale that is not possible with traditional manual workflows. It is driven by the growing demand for virtual assets in both the creative industries, virtual worlds, and increasingly data-hungry deep model training. 3D scene and layout generation plays a central role in automatic asset generation, as much of the demand is for the types of real-world scenes we see and interact with every day, such as building interiors.

Deep generative models for assets like images, videos, 3D shapes, and 3D scenes have come a long way to meet this demand. In the context of 3D scene and layout modeling, in particular auto-regressive models based on transformers enjoy great success. Inspired by language modeling, these architectures treat layouts as sequences of tokens and are particularly well suited for modeling spatial relationships between elements of a layout. For example, Para et al. [24] generate two-dimensional interior layouts with two transformers, one for furniture objects and one for spatial constraints between these objects, while SceneFormer [37] extends interior layout generation to 3D.

A main limitation of these approaches is that they do not support scene completion from arbitrary partial scenes, due to their need for a consistent sequence ordering. In bedroom layouts, for example, the bed always needs to be generated before the nightstands, which precludes completing scenes that already have nightstands, but are missing a bed. ATISS [26], which is the most current layout generation approach, tackles this problem by randomly permuting the token sequence during training, enabling scene completion from arbitrary subsets of objects.

While ATISS works well, we aim to improve on these results to enable more fine grained conditioning. We want to keep the advantage of conditioning on arbitrary subsets of objects, but we also want to extend to conditioning on arbitrary subsets of attributes. For example, a user might be interested to ask for a room with a table and two chairs, without specifying exactly where these objects should be located. Another example is to perform object queries for given geometry attributes. The user could specify the location of an object and query the most likely class, orientation, and size of an object at the given location. Our model thereby extends the baseline ATISS with new functionality while retaining all its existing properties and performance.

<!-- asset:table_1 placement:floated_onto_intro_page -->

**Table 1: Comparison of our proposed model to other state-of-the art models: Our model is the only model that can perform non-autoregressive sampling, has a set representation, is lightweight, can estimate the likelihood of an existing scene and also allows for arbitrary conditioning on any object parameter.**

|  | Generative Model | Sampling | Representation | Throughput | Likelihood Estimation | Arbitrary Conditioning |
| --- | --- | --- | --- | --- | --- | --- |
| FastSynth | CNN+VAE | AR | Set+Sequence | Low | No | ✗ |
| SceneFormer | Transformer | AR | Sequence | Low | Yes | ✗ |
| ATISS | Transformer | AR | Set | High | Yes | ✗ |
| Ours | Transformer | NAR/AR | Set | High | Yes | ✓ |

*(Visual crop: [table_1](tables/table_1.png))*

The main technical difficulty in achieving a more fine-grained conditioning is due to the autoregressive nature of the generative model. Tokens in the sequence that define a scene are generated iteratively, and each step only has information about the previously generated tokens. Thus, the condition can only be given at the start of the sequence, otherwise some generation steps will miss some of the conditioning information. The main idea of our work is to allow for fine-grained conditioning using two mechanisms: (i) Like ATISS, we train our generator to be approximately permutation-invariant and provide the condition as partial sequence that needs to be completed by the generative model. Unlike previous work, the condition is not restricted to the start of the sequence, which means that some tokens do not have full information about the condition through the autoregressive generator alone. (ii) To give our autoregressive model knowledge of the entire conditioning information in each step, we additionally use a transformer encoder that provides cross-attention over the complete conditioning information in each step. These two mechanisms allow us to accurately condition on arbitrary subsets of the token sequence, for example, only on tokens corresponding to specific object attributes.

In our experiments, we demonstrate four applications: (i) outlier detection, (ii) unconditional generation, (iii) traditional scene completion from a partial set of objects, and (iv) fine-grained conditioning on a subset of object attributes. We compare to three current state-of-the-art layout generation methods [30, 37, 26] and show performance that is on par or superior, while also enabling fine-grained conditioning, which, to the best of our knowledge, is currently not supported by any existing layout generation method.
