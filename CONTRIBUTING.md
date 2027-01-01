# Contributing

The [specification](SPECIFICATION.md) is the authority. The schemas, the script, and the skill with its [rules](plugins/transparent-agent/skills/transparent-agent/references/rules.md) implement it in their own form, so update the skill when the specification changes.

## Separation of concerns

This repository contains two distinct layers with a one-way dependency:

- **The Standard** (`SPECIFICATION.md`, `schema/`): defines the file formats, layout under `.transparent-agent/`, and writer/reader contracts. It MUST remain independent of any implementation — it must not reference the skill, `transparent_agent.py`, `open-progress.py`, or host-specific mechanisms such as the temporary `AGENTS.md` section. Anyone may write a different skill, CLI, viewer, or human-driven tool against the standard.
- **The Skill** (`plugins/transparent-agent/`): one reference implementation of the standard for AI agents. It owns `transparent_agent.py`, `open-progress.py`, the temporary `AGENTS.md` section, and agent-facing instructions.

## Transparent Agent works alone

Every feature is complete with only this skill and Python installed. A workflow may add to it through an [extension](SPECIFICATION.md#extensions), but nothing here needs one, names one as a requirement, or is left out because some workflow has it. The tests use no external workflow.

The rules that a skill or an extension must keep are numbered in [rules.md](plugins/transparent-agent/skills/transparent-agent/references/rules.md). The guide for extensions and the review of a skill refer to them there. Numbers are never reused. After a change to the rules or to the review, try the review on its [sample](tests/review-sample/README.md).

## Check

```sh
python -m unittest discover -s tests
```

It needs Python 3.9 or later, Git, and nothing else.

`scripts/3rd-party/yaml` is PyYAML 6.0.3, the `lib/yaml` folder and the license of its source archive from PyPI, unchanged. It reads flow files, so that nothing is installed. To update it, replace the whole folder with that of a newer release and name the version here.

## Versions

The standard and the skill each have their own version, by [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

| Version of   | Written in                                                                                                               | Tag                |
| ------------ | ------------------------------------------------------------------------------------------------------------------------ | ------------------ |
| the standard | `SPECIFICATION.md`, `metadata.spec-version` in `SKILL.md`, and `SPEC_VERSION` in `transparent_agent.py`                  | `v<version>`       |
| the skill    | `plugins/transparent-agent/plugin.json`, `metadata.version` in `SKILL.md`, and `SKILL_VERSION` in `transparent_agent.py` | `skill-v<version>` |

Which number of the standard's version a change raises:

| Change                                                                             | From 1.0.0 on                      | Before 1.0.0  |
| ---------------------------------------------------------------------------------- | ---------------------------------- | ------------- |
| An existing reader would misread the file, or an existing agent would break a rule | first number, and `format` with it | second number |
| Something new that existing readers may ignore, such as an optional field          | second number                      | second number |
| Wording                                                                            | third number                       | third number  |

## Release

A release is made by tagging: there is no other step, and the badges in the README show the latest tags.

1. Set the version, and give it a dated entry in `CHANGELOG.md`, where an entry of the skill is named `skill-v<version>`.
2. Commit that to `main`.
3. Tag the commit and push the tag:

   ```sh
   git tag -a v0.9.0 -m "Transparent Agent 0.9.0"
   git push origin v0.9.0
   ```

   For the skill, the tag is `skill-v1.0.0`.

The plugin is installed by copying its skill, so nothing in `plugins/transparent-agent/skills/` may link out of it except to a full URL.

The `LICENSE` in the skill folder is a copy of the one at the root, and a test compares the two.
