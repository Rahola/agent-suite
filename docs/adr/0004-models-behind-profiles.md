# ADR 0004: Models behind profiles, three ways of access

Status: accepted

## Context

The test suite's next step compares the same agent on different models. Models can be reached in three ways, each with different credentials, costs and limits: a provider's API with an API key, a local model (Ollama), and a monthly subscription that comes without an API key.

## Decision

1. **A package of its own, `agent-providers`**, that depends only on the contract. The runtime does not know it; it receives a ready `ModelProvider` object.
2. **A model is referred to with the string `profile:model`.** The profile says how the model is reached. Built-in profiles cover the common cases, and a YAML file adds or changes them.
3. **Three adapters:**
   - The Claude API through the official SDK.
   - An OpenAI-compatible API over plain HTTP. Covers OpenAI, Mistral, Ollama and most others.
   - A command-line bridge for subscriptions: runs the provider's own tool as a text model.
4. **A prompted tool protocol** for text models (subscriptions and local models without tool support). The mode is recorded, because it is not comparable with native tool calls.
5. **Keys only in environment variables.** The profile names the variable. There is no key field.
6. **A live conformance check** (`agent-providers check`) is a precondition for including a model in a comparison.

## Consequences

Good:

- A new OpenAI-compatible provider is a profile of a few lines, not code.
- The same command works with a key, locally and with a subscription.
- The adapters are tested without a network, with a fake transport layer.

Bad:

- The subscription bridge is slow, consumes tokens and depends on the provider tool's options and terms of use. It suits experiments, not continuous measurement.
- OpenAI compatibility is in practice a family of dialects. Deviations are handled with the profile's `params` field, and if that is not enough, the provider needs an adapter of its own.
- The contract grew by two fields (`finish_reason`, `provider_state`).

## Alternatives considered

- **A general library for all providers (e.g. LiteLLM).** Rejected for now: a large dependency in place of two small adapters, and it does not solve subscriptions. It can be added as one profile type if the number of providers grows.
- **Using the subscription's credentials directly against the API.** Rejected: the providers' terms do not allow it. The bridge only uses the provider's own tool.
- **The providers' own SDKs for all.** Rejected: the OpenAI-compatible format is one adapter for many, and plain HTTP keeps the request format visible.
