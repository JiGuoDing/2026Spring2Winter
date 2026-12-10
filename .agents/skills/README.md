# Project Agent Skills

This directory is the repository-level discovery root for Codex, Antigravity (`agy`), and DSH. Each subdirectory contains a `SKILL.md` entrypoint.

The working copies are maintained under `MasterGraduationProject/.agents/skills/`. This directory mirrors those skills so every tool discovers them from the Git repository root.

After changing a skill in the working copy, synchronize the registration mirror with:

```powershell
$source = 'MasterGraduationProject/.agents/skills'
$target = '.agents/skills'
foreach ($name in 'codex-cowork','local-codex','session-handoff','session-resume') {
    Copy-Item -LiteralPath (Join-Path $source $name) -Destination $target -Recurse -Force
}
```
