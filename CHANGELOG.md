# Changelog

## [0.7.0-rc2](https://github.com/jacobcbeaudin/decktalk/compare/v0.7.0-rc1...v0.7.0-rc2) (2026-12-07)


### ⚠ BREAKING CHANGES

* written no longer lists a section video the run kept. An unknown [section.params] key fails at load. init prints a different file count.
* TAKE_WORD_CUT and CUT_SPEECH no longer fail a build. A word's end in a words file is the end of its last letter or digit.
* install.sh and the conda channel are removed. The result and event schemas under schemas/v1 are removed. [project] name must match [A-Za-z0-9][A-Za-z0-9._-]*. TAKE_SILENT and TAKE_WORD_CUT fail a build.

### Bug Fixes

* close the audit findings and remove the second install channel ([#99](https://github.com/jacobcbeaudin/decktalk/issues/99)) ([2b00dbb](https://github.com/jacobcbeaudin/decktalk/commit/2b00dbbfc69de480033cad3358ea4bf019ede193))
* correct defects found by running the documentation ([#106](https://github.com/jacobcbeaudin/decktalk/issues/106)) ([59ab26e](https://github.com/jacobcbeaudin/decktalk/commit/59ab26edca869948e47991da64b8640764b34f7f))
* end a word on its last letter so a voiced build runs ([#103](https://github.com/jacobcbeaudin/decktalk/issues/103)) ([10ca3a0](https://github.com/jacobcbeaudin/decktalk/commit/10ca3a0859ad73a5295dfe02b3dc0e6808e2b967))

## [0.7.0-rc1](https://github.com/jacobcbeaudin/decktalk/compare/v0.6.0...v0.7.0-rc1) (2026-11-08)


### Features

* **install:** Pixi owns the environment, for contributors and users ([4902b93](https://github.com/jacobcbeaudin/decktalk/commit/4902b93c0b3ad84d5256d645022d760297748756))


### Bug Fixes

* **media:** draw the page once before the hold freezes its clock ([f1862cd](https://github.com/jacobcbeaudin/decktalk/commit/f1862cdf6154efbe652af1c9789db6bc2f90a704))
* **media:** hold the clock only after the runtime is ready ([0e300ad](https://github.com/jacobcbeaudin/decktalk/commit/0e300adf42c0788fb11a2cc5d1f92fc6ade70f92))

## [0.6.0](https://github.com/jacobcbeaudin/decktalk/compare/v0.6.0-rc1...v0.6.0) (2026-10-14)


### Documentation

* measure the release that the README and the numbers page describe ([9335e98](https://github.com/jacobcbeaudin/decktalk/commit/9335e989deca3284d3f3b16359ff89179d2fe4c9))

## [0.6.0-rc1](https://github.com/jacobcbeaudin/decktalk/compare/v0.5.0...v0.6.0-rc1) (2026-10-14)


### Features

* **assemble:** match every clip's sound to the narration's loudness ([e62dd75](https://github.com/jacobcbeaudin/decktalk/commit/e62dd75387eced964a0bacbbfa41aa1c3fc54aba))
* **assemble:** write a captioned copy whose captions the page draws ([dcf2454](https://github.com/jacobcbeaudin/decktalk/commit/dcf24547246a237d15907868893d37209f58aa45))
* bound each run's events file and cut long log lines ([3e8249e](https://github.com/jacobcbeaudin/decktalk/commit/3e8249e0488b579e93fa78c2a7d27abcd39eb05e))
* bridge standard logging into the run's event stream ([1cd9010](https://github.com/jacobcbeaudin/decktalk/commit/1cd9010f5dde3730e645ced9682c55d826f6586c))
* **check:** a project's runtime copy is checked against the engine ([cf49356](https://github.com/jacobcbeaudin/decktalk/commit/cf49356d031b09127d18c9999a299500b76831cc))
* **cue:** an unresolved cue names its line and the nearest phrase ([a11096e](https://github.com/jacobcbeaudin/decktalk/commit/a11096efec853334bcbe8ec65cbc580016e2a9a1))
* dialogue, stepped recorder and motion, render speed, security and docs ([f9ced15](https://github.com/jacobcbeaudin/decktalk/commit/f9ced159414c9d99af3eecd191059fb2f78ee976))
* **film:** draw a project at its own canvas size, wide, square or vertical ([8725223](https://github.com/jacobcbeaudin/decktalk/commit/872522305abb34adcd12aebaf4eefaeb8ca4d4c2))
* **findings:** PAGE_RUNTIME_STALE judges a stale runtime copy ([d2fa57c](https://github.com/jacobcbeaudin/decktalk/commit/d2fa57c7659f7cd4a65267e4ad4e038623778cc1))
* leave a debug record naming the frames and events files a prune removes ([4a1b9cd](https://github.com/jacobcbeaudin/decktalk/commit/4a1b9cded910849541a12ac4bf58ff81c4acc35c))
* leave a standard log record for every stalled recording retried ([e56a1ac](https://github.com/jacobcbeaudin/decktalk/commit/e56a1ac40993524780279fbcaeb03c4490faa80f))
* **media:** an element row carries its stagger's child count ([95b3ef5](https://github.com/jacobcbeaudin/decktalk/commit/95b3ef5410af50e2c445e3431d64c86fd8205b5e))
* **media:** ffmpeg calls honour cancel and tools.timeout_seconds ([dfce2e0](https://github.com/jacobcbeaudin/decktalk/commit/dfce2e0dfddbfd30bc8e7eb39fefa001bd4a515b))
* **narrate:** add one spend switch and a takes directory ([7b091a3](https://github.com/jacobcbeaudin/decktalk/commit/7b091a30cfdb5bf45211257444f55075c8c35a89))
* **narrate:** buy one turn again and judge each part on its own ([f566daa](https://github.com/jacobcbeaudin/decktalk/commit/f566daa2d51c0708dc4ded36369264b99291f36a))
* **narrate:** keep paid takes safe in two places ([3336d8f](https://github.com/jacobcbeaudin/decktalk/commit/3336d8f02ae6026dbe3fa6b19600a82f5e550b48))
* **narrate:** time a take that came without words through the aligner ([422f2b6](https://github.com/jacobcbeaudin/decktalk/commit/422f2b6c27b066e075e8a9ce4cfa5615489bba8f))
* **narrate:** voice a section turn by turn in dialogue ([aa1c3df](https://github.com/jacobcbeaudin/decktalk/commit/aa1c3df9d7c1a5c7f7236b79bbd5c878eb7dc5c7))
* prepare DeckTalk 0.6.0 for launch ([a2c3466](https://github.com/jacobcbeaudin/decktalk/commit/a2c3466b2f3f6a74216fe7bba5e3d59a246727b0))
* record fetch waits, verified downloads and the build lock ([75c32c1](https://github.com/jacobcbeaudin/decktalk/commit/75c32c10f279f8280dbf9e7eb08ea45984cf86ba))
* record swallowed fallbacks and a recorded page's console ([3adde98](https://github.com/jacobcbeaudin/decktalk/commit/3adde98ef206c2b1adc0da3055802cd351046c57))
* record why every cached artifact was kept or made again ([a2c8715](https://github.com/jacobcbeaudin/decktalk/commit/a2c871553234ff77f4ed4a4943eeb072ed7c0cd6))
* **record:** an untrusted page runs sandboxed, confined to its origin ([e107bee](https://github.com/jacobcbeaudin/decktalk/commit/e107beea2a6101aeff82e38f7e8c9052b5e7008b))
* **record:** record by stepping the section clock and declare motion ([6f67126](https://github.com/jacobcbeaudin/decktalk/commit/6f67126d25331e66539c2d5d6848bd3ac526c20e))
* **record:** record each section in chunks and report undeclared motion ([93d3d19](https://github.com/jacobcbeaudin/decktalk/commit/93d3d19871df91fe13dea57e987d5c9e7357b1f6))
* **record:** record page sections concurrently ([d35466c](https://github.com/jacobcbeaudin/decktalk/commit/d35466cd7eb354b76c1ce9407c54d43214fa9773))
* **runtime:** serve the page runtime from the engine ([56e2202](https://github.com/jacobcbeaudin/decktalk/commit/56e2202dc26d2dedbe797b23e5cae6b0b230487d))
* say why a run ended and where each log line was written ([edc6a7f](https://github.com/jacobcbeaudin/decktalk/commit/edc6a7ff041c96fb4f10fa54ac88468beddf5030))
* **speech:** add a closed set of voices behind one seam ([08d9e68](https://github.com/jacobcbeaudin/decktalk/commit/08d9e68844e074da2305b0576ddac9c227ea71f4))
* the 0.6 engine, a hosted engine, honest results and a smaller codebase ([fe448ec](https://github.com/jacobcbeaudin/decktalk/commit/fe448ece3d352af9ff58d8330aa9ca032c758b19))


### Bug Fixes

* apply every edit of a fix or none of them ([53cce2a](https://github.com/jacobcbeaudin/decktalk/commit/53cce2a3cc5fa69b8b20b2d33f1ef958b96dd98b))
* apply every file of a fix together, key edits included ([249c3de](https://github.com/jacobcbeaudin/decktalk/commit/249c3de5aa0b61a51379f5e163bad0383ef9820d))
* **artifacts:** the recording key names the engine that recorded it ([bdfad8d](https://github.com/jacobcbeaudin/decktalk/commit/bdfad8d8498869cdb9ed102944c6f474edf4b316))
* **artifacts:** the take index names its files by a hex digest alone ([be81985](https://github.com/jacobcbeaudin/decktalk/commit/be8198576cfee6bf5c13f613efad5104ff84b902))
* bound the frozen-frame store by removing idle frames ([6a19bda](https://github.com/jacobcbeaudin/decktalk/commit/6a19bda8cc6feb20279a16ad205177bbacdb4d04))
* bracket an IPv6 serve address and drop unused URL helpers ([22fdb8b](https://github.com/jacobcbeaudin/decktalk/commit/22fdb8b6dd60429c07eec25d4cf91fe26d232789))
* **browser:** every launch names its page policy ([0a34521](https://github.com/jacobcbeaudin/decktalk/commit/0a34521efe7ba6bfb984b9d46be65d2bc2a5d6b0))
* carry clip speech in the transcript and record exactly the frames a film plays ([40f6630](https://github.com/jacobcbeaudin/decktalk/commit/40f6630a1d4521347e076f89bb1ae6a0b1d6ea2e))
* **check:** name what reports each finding and say what to do about it ([d0bf3c3](https://github.com/jacobcbeaudin/decktalk/commit/d0bf3c3a54f57d8f9f1697f36bb00a8decb03e48))
* **check:** the price is said once, by the spend it carries ([1906697](https://github.com/jacobcbeaudin/decktalk/commit/19066975ce47f714cc091dbc8a022af0420c8a53))
* **cli:** check --fix judges again exactly what it was asked to judge ([01e4d4e](https://github.com/jacobcbeaudin/decktalk/commit/01e4d4e07686c2cf84ff8e0346056a35257e7505))
* **cli:** judge ok once and draw the storyboard once ([1ad7872](https://github.com/jacobcbeaudin/decktalk/commit/1ad7872372f1b82d132676ad7521d8ffe9700940))
* **cli:** lay a piped table out at the full COLUMNS width on Windows ([6d6312c](https://github.com/jacobcbeaudin/decktalk/commit/6d6312c1a7087aa445cec11ec848073d60b4bad1))
* **cli:** lay a piped table out at the full COLUMNS width on Windows ([f31fb1e](https://github.com/jacobcbeaudin/decktalk/commit/f31fb1e377eb14b5d57a66b4b74d3792628cf98b))
* **clip:** take a cut's sound from the film and a clip's words from the file beside it ([f9f24dd](https://github.com/jacobcbeaudin/decktalk/commit/f9f24dde71b1534bbe118550370d698455b0f3b5))
* **cli:** report each download as it arrives and say plainly what each command does ([04479f9](https://github.com/jacobcbeaudin/decktalk/commit/04479f9df26d62c98e3ee4df0792975fdd1f7eb3))
* close the launch blockers in logs, cues, the mix and the CLI ([be92765](https://github.com/jacobcbeaudin/decktalk/commit/be927653788344645bfb50c244c5dd68ca14ccf1))
* close the review findings, the ci platform rows and the edge cases ([b3385dc](https://github.com/jacobcbeaudin/decktalk/commit/b3385dc5edc0ba0cdde0c0d95c6230d372534eec))
* close what the final review found ([bc72b4b](https://github.com/jacobcbeaudin/decktalk/commit/bc72b4b774da47b31ea2f86785ff1afee913a7a1))
* count every sentence through results.counted ([724a671](https://github.com/jacobcbeaudin/decktalk/commit/724a6711ca272997389ac9361762bd7d9b5bfeca))
* count panels, rows, refusals and keys through results.counted ([1a6ed00](https://github.com/jacobcbeaudin/decktalk/commit/1a6ed00318d4c8cc192d2284c0f3dd814e1d8d05))
* **cues:** an accented or typographic word is matched whole ([91343e1](https://github.com/jacobcbeaudin/decktalk/commit/91343e18388c41563c67142a953c47ca82546437))
* fold a transcript's case the way a cue phrase is folded ([35977b0](https://github.com/jacobcbeaudin/decktalk/commit/35977b00eced96408041e826c73b836dd0f3e7e6))
* gate the section join and trust no cut without its key ([15d37b0](https://github.com/jacobcbeaudin/decktalk/commit/15d37b03a9f56896d3dc2b5586f46792f42fd46e))
* give a render section its own type and open every page through one pictures module ([1a4f683](https://github.com/jacobcbeaudin/decktalk/commit/1a4f6835d1d06e128931e2e5b0a295096e0701fd))
* hold [video] slate_color to a hex colour at load ([ab1f97a](https://github.com/jacobcbeaudin/decktalk/commit/ab1f97a5af2e376525e0180266328d74906cb0e5))
* **inputs:** every project path resolves inside the project ([e15506c](https://github.com/jacobcbeaudin/decktalk/commit/e15506c7bd4a6df0be6d6007a61091056d18e2c7))
* **inputs:** every run refuses a build tree that leads outside it ([c0662db](https://github.com/jacobcbeaudin/decktalk/commit/c0662db0ee35a571839eaeeee9ed18679f75a7d8))
* **inputs:** hold every project number to its range and name what each stage reads ([89ce7e3](https://github.com/jacobcbeaudin/decktalk/commit/89ce7e32ce667e48bb0be5a727e6a2bb7485093e))
* **inputs:** the refusals a project meets read as whole sentences ([74f3c14](https://github.com/jacobcbeaudin/decktalk/commit/74f3c14a179e30739e0c15c8f833f4ea44aac64e))
* keep an edited runtime copy unless the caller accepts the loss ([61835de](https://github.com/jacobcbeaudin/decktalk/commit/61835de786521804eb75798b266fd77ad0455a7c))
* keep stderr pure JSON lines under --events ([9366a24](https://github.com/jacobcbeaudin/decktalk/commit/9366a24e7c0bd06cbfa42bc8fe25be097484f8ac))
* keep the preview server's tracebacks and queries off stderr ([6aa9f46](https://github.com/jacobcbeaudin/decktalk/commit/6aa9f4693373d6ad30567962e9e292d1d7bfd9dc))
* key a clip's slate by what it shows so an edit redraws it ([408f69f](https://github.com/jacobcbeaudin/decktalk/commit/408f69fd0edbc895d4707d6842722a6ecedc1862))
* leave a log record with the reason when explain, chapters or the page catalog fall back ([f225858](https://github.com/jacobcbeaudin/decktalk/commit/f225858dbdaaf3575e98222331f7bc598286af0e))
* let a run waiting on the ffmpeg fetch lock be cancelled ([8b01900](https://github.com/jacobcbeaudin/decktalk/commit/8b019009ab9881a563590d335906b3dde0f3621e))
* let a stage build again its own earlier artifact that it cannot read ([2b5c041](https://github.com/jacobcbeaudin/decktalk/commit/2b5c04104b639bb412860e6eead0ac239fcb3ede))
* let check --fix replace a stale runtime copy with the engine's ([5d7062e](https://github.com/jacobcbeaudin/decktalk/commit/5d7062e0f0b1dc54f3aaaa1f08c32c9642f6581a))
* let rich read NO_COLOR so it outranks --color always ([44f35a8](https://github.com/jacobcbeaudin/decktalk/commit/44f35a8633b80b8d927cf7e5b0c47983a5e04fbf))
* **lint:** Biome is pinned once, and biome.json names that release ([5e0c11c](https://github.com/jacobcbeaudin/decktalk/commit/5e0c11cb3aa8278fe4078ecfd7799a5bf7db7604))
* **media:** ffmpeg and ffprobe get the scrubbed environment too ([d5552c6](https://github.com/jacobcbeaudin/decktalk/commit/d5552c6a66ce303564ae33f3c3808e25f74b9ed0))
* **media:** ffmpeg opens a project file with the file protocol alone ([ab2ea83](https://github.com/jacobcbeaudin/decktalk/commit/ab2ea83b751a954133c3c2edd29cda648c367507))
* **media:** the toolchain is resolved per run, not once per process ([6aad0ac](https://github.com/jacobcbeaudin/decktalk/commit/6aad0acb226af100f229bddf92fd5e93bf3ab209))
* **media:** what a page said reaches the run, not a warning log ([6903f29](https://github.com/jacobcbeaudin/decktalk/commit/6903f29317578ba4325eef176670331f68acf2f3))
* name a page label that is not text rather than raise ([ddfa0e7](https://github.com/jacobcbeaudin/decktalk/commit/ddfa0e79ab1e21843013a29757e684d456a8f121))
* **narrate:** keep every paid take in one module ([b88a2f0](https://github.com/jacobcbeaudin/decktalk/commit/b88a2f02ea5a0b00377ff88a13d0dea233204820))
* **narrate:** play a silent take as silence, write each placeholder once and drop unprinted takes ([efa6c75](https://github.com/jacobcbeaudin/decktalk/commit/efa6c7501eaa38e662f2ea6e36850d12d40a04d1))
* **narrate:** stop a failed pool by a flag so its wait always returns ([92bd7ec](https://github.com/jacobcbeaudin/decktalk/commit/92bd7ec457fc1e7a092b5cee950ef011e4dd1d4e))
* **narrate:** stop a failed pool by a flag so its wait always returns ([fb43d2f](https://github.com/jacobcbeaudin/decktalk/commit/fb43d2fb64a1aed20ada2b566832066d0400575d))
* **narrate:** stop runs from buying what they must not buy ([a3600af](https://github.com/jacobcbeaudin/decktalk/commit/a3600aff55809983b5e156cc1aab8d18d745fb9e))
* never watch the build folder a project names ([88c8720](https://github.com/jacobcbeaudin/decktalk/commit/88c87209463da077d620f48ea9ccc2c1eeefe6a3))
* open the poster page with the documents every frozen page gets ([90b50ea](https://github.com/jacobcbeaudin/decktalk/commit/90b50eadad260593bb7920429a877439d0607f2a))
* **origin:** the project root is never a served directory ([8061419](https://github.com/jacobcbeaudin/decktalk/commit/80614191811825b8871cff99814b1290365214b8))
* **pagescan:** a stagger's span counts its children, not its flag ([417460c](https://github.com/jacobcbeaudin/decktalk/commit/417460cc5bda1282cdca73759e077189514c8487))
* **pipeline:** every run-first hint is read from the pipeline table ([63e5517](https://github.com/jacobcbeaudin/decktalk/commit/63e5517bbe2d62587aee7973013bc11c150b70c4))
* price every spend through one rule shared by the stages ([0226dd5](https://github.com/jacobcbeaudin/decktalk/commit/0226dd5f25bbaa0f2663b1283e1aea401ef2a072))
* print settings values in the JSON spelling config set reads ([118fa5b](https://github.com/jacobcbeaudin/decktalk/commit/118fa5b080a895d05405654bf73811f623dc0484))
* **project:** what the load noticed is a warning on the run ([8d79164](https://github.com/jacobcbeaudin/decktalk/commit/8d7916410cac530b5e9239a88d00a1f5c1d35dc3))
* publish each page attribute's code by name, from the one code enum ([6107b4f](https://github.com/jacobcbeaudin/decktalk/commit/6107b4fa1fc55cb331392c362bb40c23f44a75eb))
* read a whole-number float as the integer key it names ([638a495](https://github.com/jacobcbeaudin/decktalk/commit/638a49562c25fef7ff8b20a43a6802b4a301a923))
* read loudnorm as JSON so a silent mix is not 0.0 LUFS ([3f55326](https://github.com/jacobcbeaudin/decktalk/commit/3f55326837af9fd0f1f29a4cd4794b00fb3ef9ae))
* read no project .env outside a run ([8c7f393](https://github.com/jacobcbeaudin/decktalk/commit/8c7f3931cdd7a257a803aef962b3114b32dbe9fc))
* read the cue schema off pydantic so it drops the line row ([a812094](https://github.com/jacobcbeaudin/decktalk/commit/a8120945022faed361046feeb6d008f3d60629b7))
* record every section that fails after a pool's first failure ([ba04bd0](https://github.com/jacobcbeaudin/decktalk/commit/ba04bd01fbbe8455060be19dc72e72a9f0762279))
* **record:** hear every change a page draws and cap each encode's threads ([aac0794](https://github.com/jacobcbeaudin/decktalk/commit/aac07940763e70fef0df7ebf714c6d384cf21bfb))
* **record:** refuse a project's programs by default and hold each page to a deadline ([46b283f](https://github.com/jacobcbeaudin/decktalk/commit/46b283f893bad421db2ab0aa1fc3cd51c18e9587))
* **record:** the page policy joins the still and recording keys ([f1131cd](https://github.com/jacobcbeaudin/decktalk/commit/f1131cd3e1ef59b8fe0977337a82bd095c648c55))
* redact every registered secret from every line and error ([8e64bd3](https://github.com/jacobcbeaudin/decktalk/commit/8e64bd3729d0dafd9c5adc4bca6cb38d9d4eb9ac))
* refuse a build directory that shares a served directory ([0f835c5](https://github.com/jacobcbeaudin/decktalk/commit/0f835c55720b163ab13c5f0cf5304ee400f74c8f))
* refuse a build lock file that cannot be a lock ([94cd803](https://github.com/jacobcbeaudin/decktalk/commit/94cd803f49cfe0e1c722da52616a4443f398120a))
* refuse a machine-scoped override given to one project ([ad5d2fa](https://github.com/jacobcbeaudin/decktalk/commit/ad5d2fa74c1751588284df12a0a25e54d6dccc02))
* refuse a section range written backwards ([b0708f6](https://github.com/jacobcbeaudin/decktalk/commit/b0708f642f23254514fe68dcc618e375c19b5590))
* refuse a settings write through a project file linked outside ([04be78d](https://github.com/jacobcbeaudin/decktalk/commit/04be78db74ae601fccdcdc400ff884e361d677c4))
* refuse an ffmpeg download the network refuses as a tool error ([e487433](https://github.com/jacobcbeaudin/decktalk/commit/e487433ba1c940a3f50cdec8ddfe8229dfcc1792))
* **release:** the performance section carries the heading the docs tag ([25bcecb](https://github.com/jacobcbeaudin/decktalk/commit/25bcecbb21c2bf0ee4ef1bd4063f3b7411907b4d))
* remove the cuts of sections the project no longer declares ([7397d4d](https://github.com/jacobcbeaudin/decktalk/commit/7397d4df0d3429ae3b3d1155e3c91289cd01be89))
* report every ignored key on the run rather than in a log line ([67e67b4](https://github.com/jacobcbeaudin/decktalk/commit/67e67b4b0ced86ed5a2743587427e074cccdc81f))
* retry a free voice, narrow four refusals and correct the docs ([e1071b8](https://github.com/jacobcbeaudin/decktalk/commit/e1071b8ee24fad9c4498014686ca9def1e8a1992))
* retry a stalled voice reply and record every attempt and wait ([ed5f323](https://github.com/jacobcbeaudin/decktalk/commit/ed5f323a88fb2a25769cee0ca21d989947a1bb45))
* **runtime:** draw a frame hook once as the page hands it over ([7db9e22](https://github.com/jacobcbeaudin/decktalk/commit/7db9e22b6a29a86a5a3f0193954e9bf40e993034))
* say a misspelled key or variable on every config verb again ([2479e2c](https://github.com/jacobcbeaudin/decktalk/commit/2479e2c7710f1523c1514d7a0c84dfbd074a06a8))
* say on a stage line how the stage ended when it did not end ok ([50724ce](https://github.com/jacobcbeaudin/decktalk/commit/50724ce1b10c736f4d526f26f7312464b6f913b2))
* say one file, one panel and one character in the singular ([4d8fe09](https://github.com/jacobcbeaudin/decktalk/commit/4d8fe09c0d9e2197cbc545bb35682a74c6cb8ace))
* say why a fix was left alone on the run and render the fixes a command applies ([057a8a4](https://github.com/jacobcbeaudin/decktalk/commit/057a8a4c17d4793937d131ace2cc7d944a8e295a))
* say why the tools keys give no encoder rather than reporting it missing ([f5b98d4](https://github.com/jacobcbeaudin/decktalk/commit/f5b98d455ff99edcfb6af185d4e432354ab9bc33))
* serve a preview the cue-times alias its docstring promises ([e63d560](https://github.com/jacobcbeaudin/decktalk/commit/e63d560ef718fbdb09b3134cce675d77db5c461b))
* **settings:** the page policy is the machine's to set ([7ea4963](https://github.com/jacobcbeaudin/decktalk/commit/7ea496352a37fd68e3b70fc267e6269ff9aae22f))
* show a recorded page's console.error as a warning ([39acf37](https://github.com/jacobcbeaudin/decktalk/commit/39acf379857fc9420610ee24f06821a66c0f3112))
* **skills:** the skills agree with what --section voices ([3692300](https://github.com/jacobcbeaudin/decktalk/commit/369230058988f0ba621862b25aec4d5dacc082f5))
* **speech:** refuse a host provider under a shipped name and send no context at zero ([6ac2dd9](https://github.com/jacobcbeaudin/decktalk/commit/6ac2dd956374c3dd7ee5d2d562e840b9cdd80f59))
* **spend:** price and cap the whole build ([1421eff](https://github.com/jacobcbeaudin/decktalk/commit/1421eff11a3a234ac83677f92994e2ef0620893a))
* **stages:** price voice and sound in one module ([c06b535](https://github.com/jacobcbeaudin/decktalk/commit/c06b535f03f96c9ce1402bb67055521bae7a7559))
* state the price in the spend gate's refusals with Spend.sentence ([dadef4d](https://github.com/jacobcbeaudin/decktalk/commit/dadef4d1024c09876f8bbfa18cccaf0875044e79))
* take a whole table out of a settings file in one write ([fc8642d](https://github.com/jacobcbeaudin/decktalk/commit/fc8642debaabb3d0492dbd6a2829031fdcd046fc))
* **tomlmap:** a mistyped key is offered the key for what it names ([725393b](https://github.com/jacobcbeaudin/decktalk/commit/725393b8b370765ebdcd32d5c045ef5485cfe4ca))
* **toolchain:** a Chromium fetch keeps its output and has a time limit ([67f586d](https://github.com/jacobcbeaudin/decktalk/commit/67f586dcfab3855346e050ed6a869b59b5cb84e1))
* **toolchain:** two cold ffmpeg fetches keep each other's download ([0610332](https://github.com/jacobcbeaudin/decktalk/commit/06103328c0c1c1895aaecfe8ca306385011ced4a))
* trace every subprocess and scrub the Playwright installer ([3548ab6](https://github.com/jacobcbeaudin/decktalk/commit/3548ab687e3288444ae3cf17cc2d334fdc1cbc11))
* **verify:** a clean build's notes are written for a first-time reader ([868f974](https://github.com/jacobcbeaudin/decktalk/commit/868f9744ce8cf26d93fc3603d20d126214fda63d))
* **verify:** cue times placed from another cues.json read as stale ([7574d17](https://github.com/jacobcbeaudin/decktalk/commit/7574d17ab074ffe111ecdc398d9b6a0137e7e32a))
* **verify:** the no-shape refusal names the project's build directory ([8ffda58](https://github.com/jacobcbeaudin/decktalk/commit/8ffda584d0bc34da01851feee39c9992ecd925fb))
* write a run's lines in the order of their seq ([c9f171c](https://github.com/jacobcbeaudin/decktalk/commit/c9f171ca99a71817bd1bf94819e3c437215dd1e5))
* write the captions and chapters together or not at all ([7244885](https://github.com/jacobcbeaudin/decktalk/commit/72448858b468d1b5199c9e716849101109dd3c97))


### Performance Improvements

* **assemble:** keep a section cut whose inputs did not move ([66abaf8](https://github.com/jacobcbeaudin/decktalk/commit/66abaf8a42b5f6493b91310fbc04632f0591e754))
* **check:** a frozen frame waits for paint rather than a fixed settle ([e4dfdfa](https://github.com/jacobcbeaudin/decktalk/commit/e4dfdfa194db66b2fcbc367bcc656ab9e9f05cf3))
* **check:** check, storyboard and the poster share frozen frames ([9cd073e](https://github.com/jacobcbeaudin/decktalk/commit/9cd073ed265e67e5517bd07062da5a358a36640e))
* close a served origin at once rather than on a half-second poll ([90a6e92](https://github.com/jacobcbeaudin/decktalk/commit/90a6e924450aa40baf52917c1b81316b44ddf33e))
* **cue:** a section's words are normalised once, not once per cue ([2385484](https://github.com/jacobcbeaudin/decktalk/commit/238548455bbec8ea5d28417438dc4b6fce9efd6b))
* fingerprint file content with BLAKE3 on every core ([64b794a](https://github.com/jacobcbeaudin/decktalk/commit/64b794a36bbf9fc7bb671a618b2785b305299da9))
* **record:** scale the cover scan and read the middle frame once ([941b32e](https://github.com/jacobcbeaudin/decktalk/commit/941b32e34dd53d61f3d9d8f8db0b23f9ae49d788))
* **verify:** decode the film once and compare every frame in process ([09606a2](https://github.com/jacobcbeaudin/decktalk/commit/09606a2f733be65cd2c8043d2d1627c6f391a0ce))
* write and read JSON no digest takes through pydantic-core ([0c8b429](https://github.com/jacobcbeaudin/decktalk/commit/0c8b4291e22ddaebfad78e18ddc6b5f5d91cd692))

## [0.5.0](https://github.com/jacobcbeaudin/decktalk/compare/v0.5.0-rc2...v0.5.0) (2026-09-26)


### Documentation

* **readme:** the install line names the release the page describes ([a047026](https://github.com/jacobcbeaudin/decktalk/commit/a0470266dcb40db9f8aa98c98f3a8315c8639e06))

## [0.5.0-rc2](https://github.com/jacobcbeaudin/decktalk/compare/v0.5.0-rc1...v0.5.0-rc2) (2026-09-25)


### Bug Fixes

* **docs:** every page's front matter parses, and the link check holds it ([2aa8b0b](https://github.com/jacobcbeaudin/decktalk/commit/2aa8b0b94db6db122e7dd979cc2f5e0fda10ee24))
* **docs:** every page's front matter parses, and the link check holds it ([5360438](https://github.com/jacobcbeaudin/decktalk/commit/53604388b5cc6fec6475eea2aed04850504c4b39))

## [0.5.0-rc1](https://github.com/jacobcbeaudin/decktalk/compare/v0.4.1...v0.5.0-rc1) (2026-09-25)


### Features

* **agents:** AGENTS.md points at the instruction set rather than repeating it ([5ef668f](https://github.com/jacobcbeaudin/decktalk/commit/5ef668f6687ca932bd725a2f3f7c8e74f57bb2a6))
* **api:** generate the exported surface as its reachable closure ([fafe20c](https://github.com/jacobcbeaudin/decktalk/commit/fafe20c22b3ec3dd2877778a551592926125f012))
* **api:** the explainer joins the exported surface ([af3a57b](https://github.com/jacobcbeaudin/decktalk/commit/af3a57b3d729dca8184c94753e505a010efef366))
* **api:** the facade and the shapes it hands back join the exported surface ([da6d6f7](https://github.com/jacobcbeaudin/decktalk/commit/da6d6f70e48f96a9e51477f4fb27f02b70b40f80))
* **artifacts:** every build file is one frozen model that reads and writes itself ([d1f9c31](https://github.com/jacobcbeaudin/decktalk/commit/d1f9c316e4be21f8a6708ad30d9dd3afad9d76da))
* **build:** six stages in one order, with the storyboard before any credit is spent ([5ae7b1e](https://github.com/jacobcbeaudin/decktalk/commit/5ae7b1e91335fbdc137348f92e5fd734c90b2cb7))
* **catalog:** walk the library's own contract once, internally ([d8ece48](https://github.com/jacobcbeaudin/decktalk/commit/d8ece4807a6fdd45386b26eb48a299d176b09e75))
* **errors:** nine codes, seven classes and one exit each ([3402c16](https://github.com/jacobcbeaudin/decktalk/commit/3402c1671c328a63d65253cf0ce4121673e1984d))
* **events:** one stream of eleven moments, with the four fields minted ([fc49aae](https://github.com/jacobcbeaudin/decktalk/commit/fc49aaeb7b65f88e097bf3b907aad21b8b7010f7))
* **findings:** one judgement with a code, a place and a fix ([16dd3ac](https://github.com/jacobcbeaudin/decktalk/commit/16dd3ac3acd27cce7dce1807b26c7a964db0eb05))
* **machine:** a measured doctor keeps the number it measured ([93662a7](https://github.com/jacobcbeaudin/decktalk/commit/93662a7d8537ec8693ad2856c5e65523999aa9b5))
* **machine:** one value for this computer, and the run every call opens on it ([722c6bf](https://github.com/jacobcbeaudin/decktalk/commit/722c6bf7e2af4f57357b98d09fd7d3a59669532a))
* **media:** a render carries the motion its settings ask for ([064e503](https://github.com/jacobcbeaudin/decktalk/commit/064e5032d4ca5ba7f910da96061bb80a5d977c7d))
* **media:** fetch Chromium on demand, the way ffmpeg already is ([e192bd7](https://github.com/jacobcbeaudin/decktalk/commit/e192bd7d026255e77094625d05e2215a13e37f4a))
* **media:** the origin serves the deck and the assets a project declares ([d808cb9](https://github.com/jacobcbeaudin/decktalk/commit/d808cb91d76649467ec8c057a817e8548295eb31))
* **media:** the recorder owns what it opens and reads the page once ([5bc87dc](https://github.com/jacobcbeaudin/decktalk/commit/5bc87dc1360a66c5eb6877d3d2c50505c987931e))
* **page:** generate the bundle, the contract and the Python vocabulary ([01dc72e](https://github.com/jacobcbeaudin/decktalk/commit/01dc72e8fa10b4937711d6d411a19c1c2ab04518))
* **page:** one home for every page attribute and every page code ([eaf0657](https://github.com/jacobcbeaudin/decktalk/commit/eaf06576ec351e518b89cefde387a0d5f1ee41c7))
* **pipeline:** declare the six stages and the artifacts between them ([286d694](https://github.com/jacobcbeaudin/decktalk/commit/286d6945de6948296c97561be38b3edb8cb85b6f))
* **project:** one object opens a directory and twelve calls move it forward ([4bc00e7](https://github.com/jacobcbeaudin/decktalk/commit/4bc00e725da22beaaaeab2f11a99993f6b463113))
* **results:** one frozen result per command, with four reserved keys ([112e97e](https://github.com/jacobcbeaudin/decktalk/commit/112e97ec10d967138a985a4be07686979e29c3a5))
* **results:** the two facts the command line derives its shared flags from ([8781df8](https://github.com/jacobcbeaudin/decktalk/commit/8781df88860e3b42e6875ba5e672e05bd8be6eea))
* **runtime:** scenes, slides and the order declared ownership gives ([9258d87](https://github.com/jacobcbeaudin/decktalk/commit/9258d870f7ac9c7105f6ea75893ce3c9a6e10aea))
* **runtime:** the clock, the warnings and the stage a deck is drawn on ([e9f2c7c](https://github.com/jacobcbeaudin/decktalk/commit/e9f2c7cf311a26a5a7e8b71206696d067f9060ef))
* **runtime:** the four modes, the preview alias and the facade ([0ea5c0d](https://github.com/jacobcbeaudin/decktalk/commit/0ea5c0d9364597f5b3bdef5917d9866967c2b43a))
* **runtime:** the four moments, the class, the swap and the transcript ([16d6a3c](https://github.com/jacobcbeaudin/decktalk/commit/16d6a3c72b654fe759d500665f7d1e5d008f606a))
* **runtime:** the recorder's telemetry moves behind one seam into the probe ([aed15b1](https://github.com/jacobcbeaudin/decktalk/commit/aed15b1bb1a563151013f94ef11653815e421e7d))
* **scripts:** one command regenerates every generated file ([e121ee1](https://github.com/jacobcbeaudin/decktalk/commit/e121ee13ca89478d33cf20d2d7d69709bff43eef))
* **scripts:** rehearse the release bump on every pull request ([0f613a3](https://github.com/jacobcbeaudin/decktalk/commit/0f613a3d98b792514c4b76d3e94fd0384e2792ee))
* **settings:** a refused value carries the line that set it ([a761feb](https://github.com/jacobcbeaudin/decktalk/commit/a761feb603a0708158e5fdf666d426d159abe6be))
* **settings:** explain one knob against the project it would change ([717cbea](https://github.com/jacobcbeaudin/decktalk/commit/717cbeaeeb1f300e8f26cd08702f63ce6760ae27))
* **settings:** the door a measurement writes a measured key through ([c1ef682](https://github.com/jacobcbeaudin/decktalk/commit/c1ef682f11836552bdec96aff0581cfe1742516d))
* **settings:** the knob table rebuilt, with the published range enforced ([e5365c1](https://github.com/jacobcbeaudin/decktalk/commit/e5365c10e97fdffa50c878e73026fa1ed1a7558b))
* **settings:** unset beside write, so a key can be taken back out ([d606563](https://github.com/jacobcbeaudin/decktalk/commit/d606563fad4da0f75553a1832a873b9daef037da))
* **site:** the site serves the schema every project file names ([7de636e](https://github.com/jacobcbeaudin/decktalk/commit/7de636e427b460c277a072a1022606994c46938c))
* **storyboard:** the four selectors that narrow the sheet to one moment ([ccb9202](https://github.com/jacobcbeaudin/decktalk/commit/ccb92026ab8b27bb636570fbd5457a23dece228c))
* **template:** AGENTS.md points at the instruction set instead of repeating it ([f0088dd](https://github.com/jacobcbeaudin/decktalk/commit/f0088dd9fecd768a7c68c58ed26817243f844603))
* **template:** the lesson example rewritten in markup, on the whole vocabulary ([290b41d](https://github.com/jacobcbeaudin/decktalk/commit/290b41dd032100646eb776ff877230f48fc302e3))
* **template:** the starter deck written in moments and local cue names ([ff1a77f](https://github.com/jacobcbeaudin/decktalk/commit/ff1a77fc4325b5d89a68c36a9a5974b65f656664))
* the 0.5.0 quality release ([8666520](https://github.com/jacobcbeaudin/decktalk/commit/8666520114fc5e9b4b6f5b88666e5bbe622b081c))
* the 0.5.0 quality release ([#33](https://github.com/jacobcbeaudin/decktalk/issues/33)) ([8666520](https://github.com/jacobcbeaudin/decktalk/commit/8666520114fc5e9b4b6f5b88666e5bbe622b081c))
* **toolchain:** a download announces itself to whoever is listening ([0d5e1b9](https://github.com/jacobcbeaudin/decktalk/commit/0d5e1b9f438be63dad55c37a722291c23f1aa9d9))


### Bug Fixes

* **api:** the closure resolves an annotation instead of reading its source text ([41c9f55](https://github.com/jacobcbeaudin/decktalk/commit/41c9f553a04f0ba0f64a79219e49f12b947fd08f))
* **assemble:** an optional clip's slate is what the project asked for ([26a8b07](https://github.com/jacobcbeaudin/decktalk/commit/26a8b076eaa9368d01c0cea1244145bb5135bdd8))
* **ci:** cue timing reports rather than gates on a weak compositor ([89eafe2](https://github.com/jacobcbeaudin/decktalk/commit/89eafe2a2dea110412a11d1ce2a0e0580135b8a6))
* **ci:** cue timing reports rather than gates on a weak compositor ([#37](https://github.com/jacobcbeaudin/decktalk/issues/37)) ([89eafe2](https://github.com/jacobcbeaudin/decktalk/commit/89eafe2a2dea110412a11d1ce2a0e0580135b8a6))
* **cli:** a run says what it did rather than what it would have done ([d2af0d0](https://github.com/jacobcbeaudin/decktalk/commit/d2af0d01ae16dbe7c7385a05b6fab18aeee0fad7))
* **cli:** every help link lands on the command's own section ([e711357](https://github.com/jacobcbeaudin/decktalk/commit/e7113577e014561cb37e85300c63385bd9560568))
* **cue:** the file a fix writes is a file the next command reads ([fd0943f](https://github.com/jacobcbeaudin/decktalk/commit/fd0943f395918fc0de2b8b2d40e0249bbc9792b2))
* **explain:** the resolved cues are read in the shape cue writes them ([de44d54](https://github.com/jacobcbeaudin/decktalk/commit/de44d54b3e7243cd1d07f2cc7672ec75a546b85c))
* **findings:** a raiser names a code and a code names every key ([8632a7d](https://github.com/jacobcbeaudin/decktalk/commit/8632a7d32fde245b5ba7707b4d5b5ea150398034))
* **findings:** one certainty per code across both registries ([e31e943](https://github.com/jacobcbeaudin/decktalk/commit/e31e9437b9b47fc6ade8bc3587855b6a5ce06836))
* **findings:** the appear-too-long sentence names the condition it judges ([23ad13d](https://github.com/jacobcbeaudin/decktalk/commit/23ad13d8b18bcc916306d38ab9db07b21e5de123))
* **media:** a path with an apostrophe in it survives the concat list ([e67a305](https://github.com/jacobcbeaudin/decktalk/commit/e67a3053cfea1ad81dd57d6bc4035b5afaa4154e))
* **media:** the machine can measure itself and the preview serves what a run does ([a476082](https://github.com/jacobcbeaudin/decktalk/commit/a4760828eaa3dc5b515ea713f25c2907853fba9d))
* **origin:** a declaration names a spelling rather than a file ([c63eeb3](https://github.com/jacobcbeaudin/decktalk/commit/c63eeb38af40f4fc52a27717e25f027619e31ecc))
* **project:** the four asks T5 left on the project facade ([1359115](https://github.com/jacobcbeaudin/decktalk/commit/135911535cf6777b396a40af3eabcfb356faf304))
* **prose:** the four semicolons the prose rule names ([ee2532d](https://github.com/jacobcbeaudin/decktalk/commit/ee2532d8b581de4d86076bc8f0976117b8a11f98))
* **results:** a config answer carries the layers under it and the arithmetic above it ([5850e87](https://github.com/jacobcbeaudin/decktalk/commit/5850e87ae8de3015c14b06030f979f507e18bdd2))
* **results:** a section may be numbered zero, and CUT_POP names the picture ([b5079c0](https://github.com/jacobcbeaudin/decktalk/commit/b5079c0d0773b550c08a49add22074a65fa0d2d7))
* **runtime:** a frozen slide hides whatever has still to arrive ([9f67025](https://github.com/jacobcbeaudin/decktalk/commit/9f6702558666ed3046d5bc1e608b29121bc3213b))
* **settings:** every sentence a knob prints names something that exists ([aacee04](https://github.com/jacobcbeaudin/decktalk/commit/aacee043021c38b81d9b5438f9dfea9c7e50ff80))
* **settings:** the measured bias claims only what a run really does ([7f9799d](https://github.com/jacobcbeaudin/decktalk/commit/7f9799d6a5a693e2de1d7a94b57170d936500e7a))
* **template:** the lesson example is summarised as what it is ([5df6e05](https://github.com/jacobcbeaudin/decktalk/commit/5df6e050c5a335c83b5e5dbd085e0b05676dd824))
* **tomlmap:** a table hands its unknown keys back instead of writing them down ([9c1ea32](https://github.com/jacobcbeaudin/decktalk/commit/9c1ea32425230b1cd500ada0af53f6f4e2a66c07))

## [0.4.1](https://github.com/jacobcbeaudin/decktalk/compare/v0.4.0...v0.4.1) (2026-09-23)


### Features

* **brand:** apply the voice identity to the mark, the graphics and the tokens ([27b40bd](https://github.com/jacobcbeaudin/decktalk/commit/27b40bd8bbc80ec867d905dc897f52f247b877c2))
* **site:** a one-line installer, and what four containers said about it ([3f4633d](https://github.com/jacobcbeaudin/decktalk/commit/3f4633d68be3d030998a546964bd14bb2c387ef8))
* **site:** group the install steps, and pin every copy of the command together ([bf6c0b2](https://github.com/jacobcbeaudin/decktalk/commit/bf6c0b2ecda325029bb5b1cf41f7c0f9a43656ba))
* **site:** name every place the edited number lives ([c13b3e3](https://github.com/jacobcbeaudin/decktalk/commit/c13b3e3b66bd79e7f65758609c52c2fc0d841081))
* **site:** one install command, and a copy button on every one of them ([b7e899e](https://github.com/jacobcbeaudin/decktalk/commit/b7e899ed5d6c0fd3085f408dc3f71a92268f5132))
* **site:** serve the installer as text, so a browser shows it ([7ecb1d9](https://github.com/jacobcbeaudin/decktalk/commit/7ecb1d9f4a344b38a20524aff45da2cac33bb1e4))
* **site:** the install moves to the header, and a section scrolled past still reveals ([ec2d858](https://github.com/jacobcbeaudin/decktalk/commit/ec2d85855ad118bdd9c2658eb311320ff3cf6db9))
* **site:** the screening-room homepage, built from the Halfway film ([9e35b38](https://github.com/jacobcbeaudin/decktalk/commit/9e35b3825c24b001af6977d08e913ed62151693d))
* the screening-room homepage, the brand it is built from, and the docs theme ([6a8fb64](https://github.com/jacobcbeaudin/decktalk/commit/6a8fb64ebea6cfef17d93aa947f58d0440cc1cb7))


### Bug Fixes

* **align:** read a data-cue element as part of the scene that holds it ([3113fc2](https://github.com/jacobcbeaudin/decktalk/commit/3113fc2f0e205883e58a6b1f08a68a3b0bed8731))
* **brand:** retire the last of the old electric blue ([aaad7d7](https://github.com/jacobcbeaudin/decktalk/commit/aaad7d7075ef4f15159a906d384634757746e4f2))
* **cli:** name the unit in the narrate cost line ([baaddf8](https://github.com/jacobcbeaudin/decktalk/commit/baaddf8e2933eb8c6a9d0b157a3e278d8e697036))
* cut each take at its sound end, and measure the cut where it plays ([82d584c](https://github.com/jacobcbeaudin/decktalk/commit/82d584cfac404dbafa5fe3dc0f52c1ece3242f8c))
* **narrate:** cut each take at its sound end so its tail is silence ([46a1633](https://github.com/jacobcbeaudin/decktalk/commit/46a1633c97a7139afcc0b1a5defe12ff3e9957c1))
* **readme:** the hero image and three links that go nowhere ([5406f75](https://github.com/jacobcbeaudin/decktalk/commit/5406f7517a9d36e858bc04024672c18e1053cdd2))
* **site:** call it Films, the same word the URLs already use ([4295258](https://github.com/jacobcbeaudin/decktalk/commit/42952588d85e54b637238c5b9fae814a1d2a0d21))
* **site:** link the extensionless path, so no internal click costs a redirect ([90e663e](https://github.com/jacobcbeaudin/decktalk/commit/90e663ee728bd2664b5258cf7a2ca8a3b222bc74))
* **site:** one sound control, and the install line keeps the weight ([b7542a1](https://github.com/jacobcbeaudin/decktalk/commit/b7542a15cf6675dc4bafad2dd3682a0a3ba172c2))
* **site:** one voice at a time, across the page ([ade79dc](https://github.com/jacobcbeaudin/decktalk/commit/ade79dcada4a3b7218c749ea96f24521313eb2bf))
* **site:** put the install line above the film on a phone, not below it ([1c428b5](https://github.com/jacobcbeaudin/decktalk/commit/1c428b5e31dff9d4e24784b2c113b2fc881f4dab))
* **site:** show the page even when the page's own script fails ([7f49b46](https://github.com/jacobcbeaudin/decktalk/commit/7f49b46c06de58b61173371d0cb815e5e40d486e))
* **site:** the film is the unmute control, and the hero has one left edge ([8667dd2](https://github.com/jacobcbeaudin/decktalk/commit/8667dd25382cee0d90968a9d545245c825283782))
* **site:** the film pages kept a nav from before the site had four pages ([13a8e27](https://github.com/jacobcbeaudin/decktalk/commit/13a8e27c399f88e3b5177730cdb00440fa2c4915))
* **tests:** busybox takes the shell as an argument, not a flag ([9d5ca87](https://github.com/jacobcbeaudin/decktalk/commit/9d5ca87a7f3b652806f28d056004ccd01c4f3f6e))
* **tests:** do not import pty at module scope, so Windows can collect ([3031095](https://github.com/jacobcbeaudin/decktalk/commit/3031095f74bd84965448254c09feb7f56bf4962c))
* **tests:** judge a build by the verdicts that exited it, not every verdict it reported ([2ead632](https://github.com/jacobcbeaudin/decktalk/commit/2ead63255893bec701a8831de792ab71ac3be80a))
* **tests:** put the late-frame rule in one place instead of in each test ([dacf801](https://github.com/jacobcbeaudin/decktalk/commit/dacf801117a2ba8e8949b9e4c47bc5faf7170e58))
* **tests:** read released versions from the changelog, not from git tags ([5496b37](https://github.com/jacobcbeaudin/decktalk/commit/5496b37177eca3ccb622ce82d7b59405ce638183))
* **tests:** wait for the reveal, refuse the voice clip, and say what went wrong ([6c60bb0](https://github.com/jacobcbeaudin/decktalk/commit/6c60bb02fe2c6ca2c61cad020e8699af4477d232))
* **verify:** place the cut check on the mix's timeline and name the cut it judges ([d665991](https://github.com/jacobcbeaudin/decktalk/commit/d665991a8037250103e30da3f9dc55731ec4ed47))

## [0.4.0](https://github.com/jacobcbeaudin/decktalk/compare/v0.3.0...v0.4.0) (2026-09-19)


### ⚠ BREAKING CHANGES

* **verdicts:** give the three counted judgements verdicts of their own
* **cli:** wire --from and --to, retire measure and check, and report a stale recording
* **narrate:** fold the narration clock into the take index, with a lead and a tail per take
* **cli:** make the CLI a package that prints one envelope and one exit code
* **assemble:** split the stage into cut, mix, loudness and publish, and write what a viewer needs
* **verdicts:** make an unparsed or missing KaTeX a certain finding
* **record:** fold measure and check into one record package
* **narrate:** identify a take by its content and price the plan before it runs
* **align:** check cues and pages against each other in both directions
* rename the vocabulary for 0.4.0

* **narrate:** fold the narration clock into the take index, with a lead and a tail per take ([5a6120a](https://github.com/jacobcbeaudin/decktalk/commit/5a6120a213de7d70ab0190bcc20c4afa65e59152))
* rename the vocabulary for 0.4.0 ([6b2a9fe](https://github.com/jacobcbeaudin/decktalk/commit/6b2a9fe552a88d86fa278d0e2ba073d53fb4c4ce))


### Features

* **align:** check cues and pages against each other in both directions ([7fd3603](https://github.com/jacobcbeaudin/decktalk/commit/7fd3603adb22b84c7e8423cdabc8598915a01e61))
* **api:** export the cut list reader ([6b81600](https://github.com/jacobcbeaudin/decktalk/commit/6b81600b635cc23619bb16065436c66d22be12c4))
* **assemble:** split the stage into cut, mix, loudness and publish, and write what a viewer needs ([5dccf25](https://github.com/jacobcbeaudin/decktalk/commit/5dccf25299eebc633e1b1841f6655a2029a607db))
* **build:** run the real verify last, and write a progress log an agent can read ([1ad53a9](https://github.com/jacobcbeaudin/decktalk/commit/1ad53a90f7b5362b9745910df0dd3b7b19b79aba))
* **cli:** make the CLI a package that prints one envelope and one exit code ([ee6bd9b](https://github.com/jacobcbeaudin/decktalk/commit/ee6bd9b4003bf46de2d8399d80a3828fff645110))
* **cli:** wire --from and --to, retire measure and check, and report a stale recording ([2289630](https://github.com/jacobcbeaudin/decktalk/commit/22896304be59b31a784ad2d679ea177be65d75ea))
* give every stage one result and enforce the five layers ([f51ba4d](https://github.com/jacobcbeaudin/decktalk/commit/f51ba4dce71bdb75ce55432e44a22b961c4ac3ae))
* **media:** fetch a pinned, SHA-256 verified ffmpeg build in place of static-ffmpeg ([ba8be62](https://github.com/jacobcbeaudin/decktalk/commit/ba8be627bb2a85d44f34badbb92c3339422cefc7))
* **media:** serve every page from a local origin, and add decktalk serve ([dc238f5](https://github.com/jacobcbeaudin/decktalk/commit/dc238f54b5b5ec501243073ef94e8a8c9b095f5d))
* **narrate:** identify a take by its content and price the plan before it runs ([0ac39c4](https://github.com/jacobcbeaudin/decktalk/commit/0ac39c44b11f228d5c90c0db7c20a0a7154c9225))
* **providers:** keep the ElevenLabs key on an https ElevenLabs host ([5d3b94d](https://github.com/jacobcbeaudin/decktalk/commit/5d3b94ddad1b9e67ec25765936a0fed9fb64dfa6))
* **record:** fold measure and check into one record package ([b02e56b](https://github.com/jacobcbeaudin/decktalk/commit/b02e56b8d77de9d101f43e8989df59a135bc99c2))
* **record:** keep a section whose scene, assets, words and cues are unchanged ([bf371fa](https://github.com/jacobcbeaudin/decktalk/commit/bf371fa15cde9ffdebdcf956cf93cfaefc121abf))
* **runtime:** rebuild the page runtime on markup slides and close the first-frame race ([39aab42](https://github.com/jacobcbeaudin/decktalk/commit/39aab42498a62c711652acb08b2e9bf0d6ac3865))
* **runtime:** write each reveal's description on the cue log row the transcript reads ([fe107ee](https://github.com/jacobcbeaudin/decktalk/commit/fe107ee4efc76f72bba27d232e83480251ddd489))
* **scaffold:** make init write a small starter, an example, the skills and AGENTS.md ([fcea3e8](https://github.com/jacobcbeaudin/decktalk/commit/fcea3e83643ae0fc407ef314fc6c5ee02fc2b88e))
* **scaffold:** ship KaTeX inside the wheel ([cbcad35](https://github.com/jacobcbeaudin/decktalk/commit/cbcad3544d7021393cfbdaf6c507b8681a27b1a7))
* **screenshots:** give every written PNG a row, and add --json ([93cb221](https://github.com/jacobcbeaudin/decktalk/commit/93cb2212d3844fe0c951a07ff4c2e72327f7974d))
* **scripts:** check every internal docs link and the navigation ([21c8a63](https://github.com/jacobcbeaudin/decktalk/commit/21c8a631ef39778ad76c37f327fce4d5536f502d))
* **skills:** ship the six skills an agent works from, and a test that keeps them true ([b237a47](https://github.com/jacobcbeaudin/decktalk/commit/b237a47fdc09438e1c6929219f5d766dc2a88be7))
* **status:** read the four input files against each other, and report the run ([b8c9298](https://github.com/jacobcbeaudin/decktalk/commit/b8c92985be3f622fe9bd4034cec839c1152648ed))
* **verdicts:** give the three counted judgements verdicts of their own ([5a7ed81](https://github.com/jacobcbeaudin/decktalk/commit/5a7ed8198bda15d318540ebb1f8bf13ca8c1995a))
* **verdicts:** make an unparsed or missing KaTeX a certain finding ([7eec66c](https://github.com/jacobcbeaudin/decktalk/commit/7eec66cff8043e3693ef61969b21f7f91274ddb6))

## [0.3.0](https://github.com/jacobcbeaudin/decktalk/compare/v0.2.1...v0.3.0) (2026-09-15)


### Features

* **beats:** warn when a cue phrase occurs more than once in its section ([1174081](https://github.com/jacobcbeaudin/decktalk/commit/1174081fd0a1f49c855c779f9123fe9615cf2b55))
* **clip:** add decktalk clip and decktalk words ([846de9f](https://github.com/jacobcbeaudin/decktalk/commit/846de9f4f857f8d1621875f232b0ed9ff1f856bb))
* **narrate:** add lead_seconds and tail_seconds, and allow hold_seconds on any page section ([ce4baf9](https://github.com/jacobcbeaudin/decktalk/commit/ce4baf9b0006a8489d8ea9efc8fbbb55f51b2105))
* **narrate:** print the take plan in a dry run, and add --json ([bd34f89](https://github.com/jacobcbeaudin/decktalk/commit/bd34f890c8515d0ce969f762ba46d9f39332336e))
* **preflight:** check a voiced build before it spends credits or records ([6af0507](https://github.com/jacobcbeaudin/decktalk/commit/6af050748dd21332306bac1cbeb0bfa96445207d))
* **runtime:** list each step's cues in the catalog, and freeze just before a cue ([fe329dd](https://github.com/jacobcbeaudin/decktalk/commit/fe329ddc1c2678314d3a3ecee5dc52b937632ab4))
* **verify:** check that the cut into a carries_previous section does not pop ([91e6578](https://github.com/jacobcbeaudin/decktalk/commit/91e6578a842f8cd3db1d929751597cb9d88dd251))
* **verify:** mark a cue that passes by a thin change as THIN CHANGE? ([ffc09b6](https://github.com/jacobcbeaudin/decktalk/commit/ffc09b64f948c3e94f654999e55d28560215778c))


### Bug Fixes

* **assemble:** warn about a recording that measure has not read ([95896c0](https://github.com/jacobcbeaudin/decktalk/commit/95896c01f38cf80c075fd8c93c1157867b79abb5))
* **narrate:** refuse a silent run over voiced takes unless forced ([6517ebc](https://github.com/jacobcbeaudin/decktalk/commit/6517ebccf5629812ab1d0c938a4797515f6ab7db))
* **narrate:** stop padding a cached take again on every run ([93d643a](https://github.com/jacobcbeaudin/decktalk/commit/93d643ac7f3ad772c20534a0850eee3e59c9c9e9))
* **verify:** count only the sections in decktalk.toml ([32112eb](https://github.com/jacobcbeaudin/decktalk/commit/32112ebd8686f6b2a82efd1606ed6630f5d26fa0))
* **verify:** fit probes and controls between close cues ([f4dee0e](https://github.com/jacobcbeaudin/decktalk/commit/f4dee0ea54372c0e2e8f025a50708737901ce39b))

## [0.2.1](https://github.com/jacobcbeaudin/decktalk/compare/v0.2.0...v0.2.1) (2026-09-14)


### Features

* **assemble:** caption the speech inside a clip section from its words file ([cf5b938](https://github.com/jacobcbeaudin/decktalk/commit/cf5b9388866a669d85c538cb3250ceb5cc1bd6c5))
* **captions:** break captions at sentence ends ([3a7df4c](https://github.com/jacobcbeaudin/decktalk/commit/3a7df4cbc470defc7a2d6460d72dc1ddbd36df82))
* **chapters:** merge consecutive sections with the same title into one chapter ([0191f1b](https://github.com/jacobcbeaudin/decktalk/commit/0191f1b17cdf6d4bd4dfcb753f1b59ba227d5025))
* **narrate:** keep a renumbered section's take by copying it to the new name ([41ced3f](https://github.com/jacobcbeaudin/decktalk/commit/41ced3ff188c1e4db83f5341289eeed37bc24b93))
* **template:** port the approved demo film's lesson into the scaffold ([0f5332a](https://github.com/jacobcbeaudin/decktalk/commit/0f5332a8d6cd31d8c1131f6bf3471e83ddaac516))
* **template:** port the v16 demo film's edit into the scaffold ([a530783](https://github.com/jacobcbeaudin/decktalk/commit/a530783abd2f52924457929dc95711589d89da93))

## [0.2.0](https://github.com/jacobcbeaudin/decktalk/compare/v0.1.0...v0.2.0) (2026-09-14)


### Features

* a demo deck built to a fifteen-person review, with a WebGL loss surface ([148e59f](https://github.com/jacobcbeaudin/decktalk/commit/148e59f0dbdacd6c94de9ae58e3a6b0fa802d148))
* captions, chapters, measured cue offsets, and a loudness pass that hits its target ([27a8c1d](https://github.com/jacobcbeaudin/decktalk/commit/27a8c1d77ea1d38a477cf27e8123f0030dc83003))
* close on "Update your video the way you update a doc." ([339dfe9](https://github.com/jacobcbeaudin/decktalk/commit/339dfe990cda887f0063b16cb60ff2f753340bce))
* closing scene, a cut check in verify, and a cover that survives a late capture ([b1e1cdd](https://github.com/jacobcbeaudin/decktalk/commit/b1e1cdd5bf46637530a50f65009fe3c114e5abf0))
* demo deck after the round-two design and content review ([1c5e44c](https://github.com/jacobcbeaudin/decktalk/commit/1c5e44cbe724e37bf0650708a069c7d4928ab2f2))
* demo v10, the storytelling panel's rewrite of all five scenes ([8754f83](https://github.com/jacobcbeaudin/decktalk/commit/8754f83aff96f5791be69449c260a21a1339aa2c))
* demo v11, a lay lesson on how AI learns, with a slot for B-roll ([dd9147e](https://github.com/jacobcbeaudin/decktalk/commit/dd9147ee93be0a0a6d08aea5123733a417278c38))
* **demo:** a ball walks the too-long and too-short paths as their markers appear ([e25bade](https://github.com/jacobcbeaudin/decktalk/commit/e25bade3033a011d055280343753924b9a6d24a2))
* lesson-shaped scaffold, vendored KaTeX, pause directions, and page warnings ([5ee46a8](https://github.com/jacobcbeaudin/decktalk/commit/5ee46a8f27898a76d403b8d511ca53e93698d8b2))
* machine-readable output and one exit policy for the read-only commands ([393cbf8](https://github.com/jacobcbeaudin/decktalk/commit/393cbf8e109c2b7bce761c3a1695863dc3dcdad4))
* pass the slide and cue context to handlers, freeze at one cue, and warn on unreachable reveals ([675894d](https://github.com/jacobcbeaudin/decktalk/commit/675894d153dccfd635580991f86edad5dac83e46))
* play a clip between page sections, with the narration paused around it ([e884b29](https://github.com/jacobcbeaudin/decktalk/commit/e884b293551db437c0a485f79af5e47c2d10f98d))
* **record:** log when each cue was due, ran, and drew in the sidecar ([a9a25b3](https://github.com/jacobcbeaudin/decktalk/commit/a9a25b3801ada0e5be8c0d9c881f8b8743d99247))
* **record:** pass the previous section's words as prevwords, so scene 2 carries the Open's real count times ([04cb547](https://github.com/jacobcbeaudin/decktalk/commit/04cb547cdc315054c974d943c36d90ef68ff2320))
* refine the graphics and adopt the four-tick mark ([142f511](https://github.com/jacobcbeaudin/decktalk/commit/142f511310a7b31ea04459fbcbfb77512f93d928))
* show the function before naming it in the demo, and close on decktalk.app ([f9f251f](https://github.com/jacobcbeaudin/decktalk/commit/f9f251fd804f7d3b1022deb28aea3c2cb3c09955))
* **site:** host the demo video with the homepage ([fecdfa2](https://github.com/jacobcbeaudin/decktalk/commit/fecdfa2dcc0762e282f5fc87172ef2487c8ca8e4))
* social card, README rebuilt around the lesson scaffold, and limiter headroom ([2a4a93b](https://github.com/jacobcbeaudin/decktalk/commit/2a4a93bd0fa183b40aae22787bec5fe32233d0b8))
* teach the learning rate honestly in the demo's gradient descent scene ([0b8a958](https://github.com/jacobcbeaudin/decktalk/commit/0b8a95883617a28c1eb74c6f46118c58910696f0))
* **template:** open the lesson on its title and bring in the rules card on "rules" ([e596540](https://github.com/jacobcbeaudin/decktalk/commit/e596540019a6e7340e332a1d80dd9d87a06c254e))
* **template:** scaffold the v12 demo film ([ce17e25](https://github.com/jacobcbeaudin/decktalk/commit/ce17e256ee1b59fcdb1b0463acd8216fc221510e))
* verify every cue by default, catch unknown cue ids, and keep clips at the edges ([bd6c236](https://github.com/jacobcbeaudin/decktalk/commit/bd6c2365ca3d1691ff71705dbba5a05ff4a2fbc4))


### Bug Fixes

* accept -v and -q after the command, export result types, and report unexpected errors cleanly ([ffd86ad](https://github.com/jacobcbeaudin/decktalk/commit/ffd86ad00fd9878b7c28bb3998319612e0767952))
* captions keep the script's punctuation and the onset scan sees low-contrast reveals ([24357b7](https://github.com/jacobcbeaudin/decktalk/commit/24357b7a5ed10fcb1a984c8629f47b7be87abf3a))
* count only the part of a frame stall that falls after narration starts ([1be18ee](https://github.com/jacobcbeaudin/decktalk/commit/1be18eebae076cd8f89df37cb3ddc477c339046b))
* cover the page until the clock starts so a cut cannot miss the marker ([f33a2d9](https://github.com/jacobcbeaudin/decktalk/commit/f33a2d94c3872ad932798395d05904ad9c1038dc))
* define gradient descent before the surface appears, and hand off once at the edit ([1b25627](https://github.com/jacobcbeaudin/decktalk/commit/1b25627b091a0553435b9cc5e6eb041b454b106f))
* exact frame seeks on every ffmpeg build, and sidecars that explain synced reveals ([2499312](https://github.com/jacobcbeaudin/decktalk/commit/249931205f61c076273fc997338c5e0748402aef))
* fail check on a page error, warn on bad TeX and dead cues, ease the ball steps out, and keep doctor from downloading ([171f4bf](https://github.com/jacobcbeaudin/decktalk/commit/171f4bf654c0a88fa6c10f01c692cb69862ce111))
* **narrate:** pad cached takes to min_tail_seconds ([df93b08](https://github.com/jacobcbeaudin/decktalk/commit/df93b087172e56ee098f6e034507539dc5023c40))
* print a skipped verify row's reason once ([2cf727d](https://github.com/jacobcbeaudin/decktalk/commit/2cf727d38d4787a5fbcf00764f018d36f00422f1))
* quote scene 3's real length in the edit scene and give the close a beat ([7f368cc](https://github.com/jacobcbeaudin/decktalk/commit/7f368cc999818551585a8da4f62e27a436c763c2))
* read and write every text file as UTF-8, so init works on Windows ([645aebc](https://github.com/jacobcbeaudin/decktalk/commit/645aebc79fe183cc6dc3b8898fabe14ac4468874))
* **record:** keep frames flowing after the cover so still pages record reveals on time ([0abcf45](https://github.com/jacobcbeaudin/decktalk/commit/0abcf4532d7ec8b1254e6e795355e95d40beeb5c))
* report unknown cue ids from beats instead of stopping before the table ([63208b9](https://github.com/jacobcbeaudin/decktalk/commit/63208b98518df26d254ab07df8675b5da4c9cef7))
* **runtime:** draw the preview index in the page's own colors ([5eec565](https://github.com/jacobcbeaudin/decktalk/commit/5eec565d761f7a0e0265e90c0f56a7dd8f6d0c2f))
* say the thesis once in the demo deck ([a677391](https://github.com/jacobcbeaudin/decktalk/commit/a677391b3d7b10f52c02474ecca54370f241046e))
* start the clock on the next frame, detect and retry stalled recordings, and make frame comparisons build-proof ([91cd81c](https://github.com/jacobcbeaudin/decktalk/commit/91cd81c3de6846ae0f338a8875447870994d1d8f))
* timeline positions from decoded audio, word-synced reveals, a click test for sync, and a scaffold that teaches gradient descent ([9b38bc2](https://github.com/jacobcbeaudin/decktalk/commit/9b38bc23cfb177853e4e283c6a84c681057ae541))
* trim the scanned span per stream so the looped reference frame is not seeked past its end ([028c845](https://github.com/jacobcbeaudin/decktalk/commit/028c84501cc976655cb8e3250f2cb2c5d6b11e97))
* **verify:** compare luma only, so a static colored frame reads zero ([d74bdc6](https://github.com/jacobcbeaudin/decktalk/commit/d74bdc6ca2f7b9f1a3e8a5ec0e8b680344ead6ac))
* **verify:** confirm each onset on 8 by 8 blocks, so encoder ringing never reads as an early reveal ([8e9887a](https://github.com/jacobcbeaudin/decktalk/commit/8e9887afa7a48b9961b83b98c175ab571b66806f))
* warm every scene 3 mesh so no cue freezes the page on its first draw ([938f9a3](https://github.com/jacobcbeaudin/decktalk/commit/938f9a3637f2a90756e176e1185c3844f755f485))
* warm the scene 3 figure at its real drawing state before narration starts ([90807c4](https://github.com/jacobcbeaudin/decktalk/commit/90807c4cdd8844a67690a93edc1f4cb41822862f))
* warn on unknown decktalk.toml keys, let doctor pass without KaTeX, and add optional clip sections ([dcc4dbf](https://github.com/jacobcbeaudin/decktalk/commit/dcc4dbf1bcdee7327d38fb57107c1074fbaf25cc))
* warn when a step mounts equations without KaTeX in cue mode ([2005a4a](https://github.com/jacobcbeaudin/decktalk/commit/2005a4a30b5e57336c1bc3fa87cc4532326525b5))

## 0.1.0 (2026-09-12)

First release. DeckTalk turns a markdown script, plain HTML slides, and an ElevenLabs
voice into one mp4 in which every reveal lands on the word that introduces it. It records
the slides in headless Chromium, cuts each section to the narration frame-exactly, mixes an
optional soundscape, normalizes loudness, and verifies the result. Chromium and ffmpeg
arrive through Python packages, and `--silent` renders a full draft without an API key.
