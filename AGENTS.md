# AGENTS.md

This file provides guidance to Codex when working with this repository.

## Project Overview

Retri is a lightweight CLI tool for automating SSH command execution and log collection across multiple servers. Written in Go, it supports Linux servers and network devices (Cisco IOS, Arista EOS, Juniper, Huawei) with interactive PTY-based prompt handling.

## Build & Test

```bash
CGO_ENABLED=0 go build -o retri -ldflags="-s -w" .
go test ./...
go vet ./...
```

## Architecture

```
main.go                  # embed + main() -> cli.Run()
internal/
  cli/cli.go             # CLI options, Run()
  config/                # structs, loading, validation, host range, target resolution
  executor/              # PTY-backed SSH automation and local/remote session recording
  logger/                # line-by-line writer with timestamps and ANSI stripping
configs/
  config.yaml            # embedded default config (created on first run)
```

## Key Design Decisions

- Automated Linux and network-device commands use PTY interactive sessions so logs retain the real terminal transcript
- Config layering: defaults < groups < device_types < hosts < env vars < CLI flags
- Uses system `ssh` command (not a Go SSH library) — respects `~/.ssh/config`
- `${VAR}` syntax in YAML is expanded at runtime

## Release

Tag push (`v*`) triggers GoReleaser via GitHub Actions → publishes `.deb` (amd64/arm64) to GitHub Releases.

## Branch Workflow

- **Always branch before pushing** — never push directly to `main`
- **One feature per branch** — keep features isolated (e.g., `feat/xxx`, `fix/xxx`, `chore/xxx`)
- Merge via PR on GitHub
- Never include execution-environment hostnames in PR titles, descriptions, or comments; use a neutral environment label instead.
- **No interactive confirmation needed** — create branch, implement, and push without asking
- **Security checks are mandatory** — verify for security issues before making changes, before committing, and before pushing
