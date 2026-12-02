/*
    Storage layer: lets SynBioSuite use different backends (local drive, Google Drive,
    OneDrive, ...) as the working directory.

    To add a new backend, create a provider in ./providers with defineProvider() (see
    defineProvider.js for the contract) and register it below.
*/

import { registerProvider } from "./registry"
import { createLocalProvider } from "./providers/localProvider"

export * from "./errors"
export * from "./paths"
export * from "./registry"
export { defineProvider, Browsers, ALL_BROWSERS, CHROMIUM_BROWSERS } from "./defineProvider"


// Built-in providers
registerProvider(createLocalProvider())
