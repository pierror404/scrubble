.

├── AGENTS.md                      # DEV: rules for AI coding sessions

├── Atlas/                         # C++ middleware for the Raspberry Pi

│   ├── Architecture/

│   │   ├── API\_Generator.cpp/.h               # \* Atlas course code, adapted: XML services → plugins, executes calls

│   │   ├── Attachment\_Engine.cpp/.h           # \* Atlas course code, unmodified, unused

│   │   ├── Communication\_Manager.cpp/.h       # \* Atlas course code, adapted: MQTT publish thread, TCP :6668 server

│   │   ├── GeneratedServices/                 # \* Atlas course code (service.tpl, Service.cpp, Makefile);

│   │   │                                      #   GEN: the service/<n>/ folders built at runtime

│   │   ├── Identity\_Parser.cpp/.h             # \* Atlas course code, adapted: builds identity tweets

│   │   ├── IoTDDL\_Parser.cpp/.h               # \* Atlas course code: tinyxml2 wrapper

│   │   ├── Knowledge\_Tweeting\_Manager.cpp/.h  # \* Atlas course code, adapted: service/relationship tweets

│   │   ├── Objects\_Engine.cpp/.h              # \* Atlas course code, unmodified, unused (OMA LwM2M)

│   │   ├── System\_Functions.cpp/.h            # Atlas course code, unused (guide: "from the original Atlas")

│   │   └── architect.cmake                    # \* Atlas course CMake file listing the architecture sources

│   ├── ConfigurationFiles/

│   │   └── Atlas\_IoTDDL.xml       # DEV: your thing AT\_BoarAirSensor, its services and C formulas

│   ├── Main/

│   │   ├── AtlasMain.cpp          # \* Atlas course entry point, probably untouched

│   │   └── CMakeLists.txt         # \* Atlas course file, adapted (aarch64 build)

│   ├── README.md                  # DEV: Italian deploy guide

│   ├── bin/Atlas                  # GEN: prebuilt ARM64 binary compiled from the C++ above

│   ├── build.sh                   # DEV: cmake build script

│   ├── lib/                       # OSS: third-party C/C++ libraries

│   │   ├── CoAPLib                # OSS: CoAP, unused

│   │   ├── CppMicroServices-COPYRIGHT / -LICENSE   # OSS: licence files

│   │   ├── JSON                   # \* OSS: RapidJSON

│   │   ├── OMALib                 # \* OSS: Wakaama (OMA LwM2M), unused

│   │   ├── PahoMQTT               # OSS: Paho MQTT C

│   │   ├── bin                    # \* OSS: CppMicroServices tools (usResourceCompiler4)

│   │   ├── include                # \* OSS: CppMicroServices and other headers

│   │   ├── lib                    # \* OSS: CppMicroServices and other built libraries

│   │   └── tinyxml                # \* OSS: tinyxml2

│   └── run.sh                     # DEV: start script

├── CHECKPOINT.md                  # DEV: project status

├── IoT\_GUIDEipynb.ipynb           # \* course material: an IoT guide notebook handed out with the course, not your code

├── PLAN.md                        # DEV: the plan (requirements, decisions D1–D13)

├── PROJECT.md                     # DEV: pointer to PLAN.md

├── QUESTIONS.md                   # DEV: closed questions

├── README.md                      # DEV: planning notes, run instructions, licence table

├── apps/

│   ├── AirControl.iot             # DEV: sample app (Lab 4 Part II demo)

│   ├── NightWatch.iot             # DEV: sample app with LOOP

│   └── ProvaAndrei.iot            # \* DEV: a test app a teammate (Andrei) saved through the IDE's `save`

├── build.mjs                      # DEV: build script

├── directive\_conflicts.md         # DEV: prompt-vs-guidelines conflicts

├── docs/

│   ├── Guidelines.pdf             # course material (not yours, not open source)

│   ├── guideline-conflicts.md     # DEV: pointer file

│   └── tweets.md                  # DEV: tweet formats

├── lang/

│   ├── ast.js                     # DEV

│   ├── graph.js                   # DEV

│   ├── iot.grammar                # DEV: Lezer grammar

│   ├── iot.parser.js              # GEN: Lezer generator output, committed

│   ├── iot.terms.js               # GEN: same

│   ├── print.js                   # DEV

│   ├── run.js                     # DEV: ported from your Lab 4 orchestrator

│   └── validate.js                # DEV: error wording from Lab 4

├── node\_modules/                  # GEN/OSS: all of it, created by `npm install`

│   ├── mqtt                       # OSS: MQTT.js (the only runtime dependency)

│   ├── drawflow                   # OSS: source of the public/vendor copy

│   ├── esbuild, @esbuild/win32-x64 # OSS: bundler; the win32 build \* means someone developed on Windows

│   ├── @codemirror/{state,view,language,commands,lint}  # OSS: CodeMirror 6

│   ├── @codemirror/streamparser   # \* OSS: leftover or early dependency, the guide doesn't list it

│   ├── @lezer/{lr,highlight,generator}, @lezer/common   # OSS: Lezer (common is \* a dependency of the others)

│   ├── style-mod, w3c-keyname, crelt, @marijn/find-cluster-break   # \* OSS: transitive deps of CodeMirror

│   └── everything else (ws, socks, readable-stream, bl, buffer, worker-timers\*, tslib, @types/\*, ...)

│                                  # \* OSS: transitive deps of mqtt or the toolchain

├── package-lock.json              # GEN: npm lockfile

├── package.json                   # DEV: scripts and dependencies

├── public/

│   ├── bottom-panel.js            # DEV

│   ├── dev/probe.html             # DEV: headless test probe

│   ├── editor-entry.js            # DEV: the only file that knows CodeMirror

│   ├── graph-editor.js            # DEV

│   ├── index.html                 # DEV

│   ├── main.js                    # DEV

│   ├── panel-apps.js              # DEV

│   ├── panel-devices.js           # DEV

│   ├── project.js                 # DEV

│   ├── relationship-guidance.js   # DEV

│   ├── resizers.js                # DEV: comments in Italian

│   ├── settings.js                # DEV

│   ├── style.css                  # DEV

│   ├── text-editor.js             # DEV

│   └── vendor/

│       ├── drawflow.min.css       # OSS: Drawflow, copied by build.mjs

│       ├── drawflow.min.js        # OSS: Drawflow

│       └── editor.bundle.js       # GEN: esbuild bundle of CodeMirror + Lezer + your lang/

├── server/                        # all DEV

│   ├── apps.js

│   ├── gateway-atlas.js

│   ├── gateway-sim.js             # behaviour copied from Lab 4

│   ├── index.js

│   ├── relationships.js

│   ├── runtime.js

│   └── space.js

└── tests/                         # all DEV (134 tests on node:test)

&#x20;   ├── apps.test.js

&#x20;   ├── graph.test.js

&#x20;   ├── lang.test.js

&#x20;   ├── relationships.test.js

&#x20;   ├── run.test.js

&#x20;   ├── server.test.js

&#x20;   └── space.test.js

