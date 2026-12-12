# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

delegated: Next.js and TypeScript for a local browser UI based on the ARTEX web frontend; a local orchestration layer handles challenge intake, model providers, sandboxed artifacts, and CTFd submissions.

## Users

The primary users are members of a CTF team racing to solve newly released challenges during a live competition.

## Product Purpose

OFFENSIVESOLVER watches a CTF competition, queues new challenges, assigns them to category-focused AI solvers in parallel, and submits verified flags. Success means reducing the time from challenge publication to a valid submission while keeping every solve trace visible.

## Positioning

The product combines parallel model races with a coordinator that compares solver traces and sends useful hints to stalled workers, so a team can work many newly released problems at once.

## Operating Context

The app runs locally during an authorized CTF. The user configures a competition source, a model provider or local model endpoint, the worker pool, and submission behavior. A shared dashboard shows the new-problem queue, agent activity, solver traces, and submission results.

## Capabilities and Constraints

- The first integration is CTFd. Other CTF platform adapters remain open.
- Challenges can be discovered by polling and can also be added manually.
- CTF categories drive specialist assignment; unknown categories receive fast automatic classification.
- Model access should support OpenAI API credentials, OpenAI-compatible local endpoints such as Ollama, and a locally authenticated Codex CLI when available. A ChatGPT subscription is not itself an OpenAI API key.
- Challenge artifacts and generated commands run only in an isolated local sandbox. Network access is restricted to the configured CTF challenge instance. The app does not provide a general-purpose scanner for unrelated web addresses.
- Candidate flags are confirmed by the configured CTFd challenge response. Automatic submission is a user-controlled setting.
- CTF credentials, model keys, and challenge state remain local to the user's machine.
- The performance target is inspired by the user's supplied first-blood screenshot showing several solve notifications within seconds; this is a goal, not a guaranteed benchmark.

## Brand Commitments

- Product name: OFFENSIVESOLVER.
- The main interface should follow the ARTEX web frontend structure, recolored with a red palette.
- The product is a CTF solving tool, not a general penetration-testing product.

## Evidence on Hand

- The user supplied a LISathon Auth screenshot with first-blood and first-solve notifications timestamped 12:06:53–12:07:08 KST on 2026-12-12.
- The user supplied ARTEX and Decepticon GitHub repositories and seven X posts as implementation references.
- The user supplied three TeamH4C articles about CTF agent reliability in reversing, web, and pwn challenges.
- The CTF Agent post describes parallel model races, isolated Docker sandboxes, and coordinator feedback between solvers.
- No live CTFd credentials or model keys have been supplied.

## Product Principles

- Detect a new challenge and queue it with minimal delay.
- Give each category a specialist solver while allowing independent model profiles to race.
- Let a coordinator use evidence from solver traces to unstick work quickly.
- Keep challenge scope, sandbox execution, and flag submissions tied to the configured CTF.
- Make agent state and decisions easy to inspect during a live event.
