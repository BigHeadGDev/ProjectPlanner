# Third-party notices · Project Planner 1.2.0 (Windows x64)

[MIT](LICENSE) applies to original Project Planner code. The PP artwork is adapted from
Gemini-generated material. Only rights held by the project author can be granted.
Third-party materials retain their own terms. The linked originals contain controlling
copyright, permission and disclaimer texts, including additional authors.

| Component | Version | Terms | Copyright (see text for full attribution) | Original |
|---|---|---|---|---|
| CPython | 3.12.16 | PSF and incorporated notices | See original | [Text](licenses/Python/CPython.txt) |
| bzip2 | 1.0.8 | bzip2 | See original | [Text](licenses/Python/bzip2.txt) |
| expat | 2.9.0 | MIT | See original | [Text](licenses/Python/expat.txt) |
| libffi | 3.8.0 | MIT | See original | [Text](licenses/Python/libffi.txt) |
| liblzma | 5.8.4 | 0BSD | See original | [Text](licenses/Python/liblzma.txt) |
| mpdecimal | 2.5.1 | BSD-2-Clause | Copyright (c) 2008-2020 Stefan Krah. All rights reserved. | [Text](licenses/Python/mpdecimal.txt) |
| sqlite | 3.53.1 | Public domain | See original | [Text](licenses/Python/sqlite.txt) |
| zlib | 1.3.2 | Zlib | (C) 1995-2026 Jean-loup Gailly and Mark Adler | [Text](licenses/Python/zlib.txt) |
| OpenSSL | 3.5.9 | Apache-2.0 | See original | [Text](licenses/Python/OpenSSL.txt) |
| annotated-doc | 0.0.7 | MIT | Copyright (c) 2025 Sebastián Ramírez | [Text](licenses/Python-Packages/annotated-doc.txt) |
| annotated-types | 0.8.0 | MIT | Copyright (c) 2022 the contributors | [Text](licenses/Python-Packages/annotated-types.txt) |
| anyio | 4.16.0 | MIT | Copyright (c) 2018 Alex Grönholm | [Text](licenses/Python-Packages/anyio.txt) |
| bottle | 0.13.5 | MIT | Copyright (c) 2009-2024, Marcel Hellkamp. | [Text](licenses/Python-Packages/bottle.txt) |
| cffi | 2.1.1 | MIT-0 | See original | [Text](licenses/Python-Packages/cffi.txt) |
| click | 8.5.1 | BSD-3-Clause | Copyright 2014 Pallets | [Text](licenses/Python-Packages/click.txt) |
| clr_loader | 0.3.1 | MIT | Copyright (c) 2019-2026 Benedikt Reinartz | [Text](licenses/Python-Packages/clr_loader.txt) |
| fastapi | 0.168.3 | MIT | Copyright (c) 2018 Sebastián Ramírez | [Text](licenses/Python-Packages/fastapi.txt) |
| h11 | 0.16.0 | MIT | See original | [Text](licenses/Python-Packages/h11.txt) |
| idna | 3.22 | BSD-3-Clause | Copyright (c) 2013-2026, Kim Davies and contributors. | [Text](licenses/Python-Packages/idna.txt) |
| opentelemetry-api | 1.46.2 | Apache-2.0 | See original | [Text](licenses/Python-Packages/opentelemetry-api.txt) |
| proxy_tools | 0.1.0 | BSD-2-Clause (source) | See original | [Text](licenses/Python-Packages/proxy_tools.txt) |
| pycparser | 3.12 | BSD-3-Clause | Copyright (c) 2008-2027, Eli Bendersky | [Text](licenses/Python-Packages/pycparser.txt) |
| pydantic | 2.14.4 | MIT | Copyright (c) 2017 to present Pydantic Services Inc. and individual contributors. | [Text](licenses/Python-Packages/pydantic.txt) |
| pydantic_core | 2.50.5 | MIT | Copyright (c) 2022 Samuel Colvin | [Text](licenses/Python-Packages/pydantic_core.txt) |
| pyinstaller | 6.22.3 | GPL-2.0-or-later + bootloader exception, Apache-2.0 | See original | [Text](licenses/Runtime/pyinstaller.txt) |
| pythonnet | 3.2.1 | MIT | Copyright (c) 2006-2021 the contributors of the Python.NET project | [Text](licenses/Python-Packages/pythonnet.txt) |
| pywebview | 6.2.1 | BSD-3-Clause | Copyright (c) 2014-2017, Roman Sirokov | [Text](licenses/Python-Packages/pywebview.txt) |
| starlette | 1.10.0 | BSD-3-Clause | Copyright © 2018, [Encode OSS Ltd](https://www.encode.io/). | [Text](licenses/Python-Packages/starlette.txt) |
| typing-inspection | 0.4.5 | MIT | Copyright (c) Pydantic Services Inc. 2025 to present | [Text](licenses/Python-Packages/typing-inspection.txt) |
| typing_extensions | 4.16.0 | PSF-2.0 | Copyright (c) 1991 - 1995, Stichting Mathematisch Centrum Amsterdam, | [Text](licenses/Python-Packages/typing_extensions.txt) |
| uvicorn | 0.58.0 | BSD-3-Clause | Copyright © 2017-present, [Encode OSS Ltd](https://www.encode.io/). | [Text](licenses/Python-Packages/uvicorn.txt) |
| react | 19.3.1 | MIT | See original | [Text](licenses/Frontend/react.txt) |
| react-dom | 19.3.1 | MIT | See original | [Text](licenses/Frontend/react-dom.txt) |
| scheduler | 0.28.0 | MIT | See original | [Text](licenses/Frontend/scheduler.txt) |
| lucide-react | 1.94.0 | ISC + MIT (Feather) | See original | [Text](licenses/Frontend/lucide-react.txt) |
| vite | 8.4.4 | MIT | Copyright (c) 2019-present, VoidZero Inc. and Vite contributors | [Text](licenses/Frontend/vite.txt) |
| domJSON | 0.1.2 | MIT | Copyright (c) 2014 Alex Zaslavsky | [Text](licenses/Frontend/domJSON.txt) |
| Microsoft.Web.WebView2 SDK | 1.0.3856.49 | BSD-3-Clause | See original | [Text](licenses/WebView2/LICENSE.txt) |

## Scope and sources

- Python includes [additional notices](licenses/Python/Additional.txt). Component versions
  use DLL metadata, module constants and the [standalone build inputs](https://github.com/astral-sh/python-build-standalone/tree/20261026)
  (notably libffi and XZ). The build recipe identifies source versions, not a binary attestation.
  OpenSSL includes libcrypto and libssl. Copyright The OpenSSL Project Authors.
- Python package texts come from installed distributions except proxy_tools 0.1.0.
  Its metadata says MIT. The [upstream license](https://github.com/jtushman/proxy_tools/blob/master/LICENSE.txt)
  supplies BSD terms for the source. Both copyright notices and the complete BSD terms are preserved.
  ClrLoader and Python.Runtime are covered by clr_loader and pythonnet respectively.
- pydantic-core includes Rust code. See [Rust copyright](licenses/Runtime/rust.txt),
  [MIT](licenses/Runtime/rust-mit.txt), [Apache 2.0](licenses/Runtime/rust-apache.txt)
  and [crate licenses](licenses/Runtime/crates.txt). The latter covers the 2.50.5 source
  Cargo.lock conservatively, excluding EFI and WASI targets, plus rustc-demangle.
  Matching license texts are printed once. This is not a list of dynamically installed packages.
- Frontend licenses come from npm packages. Vite covers the module preload helper only.
  pywebview includes domJSON.js (Copyright (c) 2013 Alex Zaslavsky; npm text also credits 2014).
  Lucide includes Feather-derived icons. No separate font is shipped.
- The [WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49)
  supplies Core, WinForms and the x64, x86 and ARM64 loaders (pywebview checks all three paths). See Microsoft's [NOTICE](licenses/WebView2/NOTICE.txt).
  WebView2 Runtime and Visual C++ v14 x64 are separately installed under Microsoft terms.
  Windows provides UCRT and API sets.
- PyInstaller's unmodified embedded bootloader and loader use its bootloader exception.
  Runtime hooks and runtime support use Apache 2.0. See the full PyInstaller terms above.
  Build tools such as Node.js, TypeScript, setuptools and its vendored dependencies are not
  shipped. Android, legacy IE interop and its polyfills are excluded.
