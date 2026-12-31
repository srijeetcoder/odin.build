#!/usr/bin/env node
"use strict";
/* odin-force: self-debug entry point, same launcher as bin/odin.js. */
process.argv[1] = require("path").join(__dirname, "odin-force.js");
require("./odin.js");
