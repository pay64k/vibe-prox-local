# Third-party notices

## Real-ESRGAN

CardSharp can download the `RealESRGAN_x4plus.pth` and `RealESRGAN_x4plus_anime_6B.pth` model weights from the official [xinntao/Real-ESRGAN releases](https://github.com/xinntao/Real-ESRGAN/releases). The RRDB model architecture in `cpu_inference_worker.py` is based on the Real-ESRGAN implementation. Weights are downloaded only after the user chooses **Install CPU AI**; they are not bundled with CardSharp.

The upstream project license is BSD 3-Clause:

```text
BSD 3-Clause License

Copyright (c) 2021, Xintao Wang
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## PyMuPDF

Prox Local uses PyMuPDF for optional PDF tint overlays. PyMuPDF is available
under the GNU Affero General Public License (AGPL) or a commercial license.
Review the applicable terms before redistributing the application. See the
[PyMuPDF licensing information](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)
and preserve upstream notices when packaging.

## Spandrel

The optional CPU runtime installs [Spandrel](https://github.com/chaiNNer-org/spandrel)
to load ESRGAN-family and SPAN checkpoints. Spandrel is MIT-licensed; its license
is included with the installed package.

## UltraSharp and SPAN model weights

The optional CPU AI installation downloads the following model weights on
request; they are not bundled with the application:

- **UltraSharp**, by Kim2091, is licensed under
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
  Model details and license attribution:
  [OpenModelDB UltraSharp](https://openmodeldb.info/models/4x-UltraSharp).
- **4xNomosUni_span_multijpg**, by Philip Hofmann, is licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  Model card and attribution:
  [Hugging Face model page](https://huggingface.co/Phips/4xNomosUni_span_multijpg).
- **2xHFA2k_LUDVAE_SPAN**, by Philip Hofmann, is licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  Model card and attribution:
  [Hugging Face model page](https://huggingface.co/Phips/2xHFA2k_LUDVAE_SPAN).

## Vulkan runtime and model weights

The optional Vulkan GPU installation downloads the standalone
[Upscayl ncnn Vulkan runtime](https://github.com/upscayl/upscayl-ncnn) release
and retains its upstream `LICENSE` file in the local runtime folder. The runtime
is AGPL-3.0 licensed; it is not bundled with Prox Local. Its source is available
from the linked repository.

The optional Vulkan model packs are downloaded on request from the
[Upscayl custom-models repository](https://github.com/upscayl/custom-models);
they are not bundled with the application:

- **RealESRGAN General x4 v3** and **AnimeVideo v3 x4** are based on
  Real-ESRGAN models by Xintao Wang et al. See the [Real-ESRGAN project and
  BSD 3-Clause license](https://github.com/xinntao/Real-ESRGAN).
- **Nomos8kSC** and **HFA2k**, by Helaman, are licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Model cards:
  [Nomos8kSC](https://openmodeldb.info/models/4x-Nomos8kSC) and
  [HFA2k](https://openmodeldb.info/models/4x-HFA2k).
