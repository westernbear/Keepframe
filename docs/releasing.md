# Keepframe releases and launch

## First registry release

1. Set the publishing source under [GitHub Pages settings](https://github.com/westernbear/Keepframe/settings/pages) to **GitHub Actions**. After merging, check that [the demo](https://westernbear.github.io/Keepframe/) loads, renders its masks, and advances a frame.
2. Configure a [pending PyPI Trusted Publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) for project `keepframe`, owner `westernbear`, repository `Keepframe`, workflow `release.yml`, and environment `pypi`.
3. Once CI passes on the default branch, tag that commit `v0.1.1` and push the tag. The release workflow checks the tag against `pyproject.toml`, builds the wheel and sdist, pushes the Linux amd64 image, publishes to PyPI, and attaches the Python distributions to the GitHub release. For later releases, update the package version, Docker build defaults, and `keepframe.__version__` before tagging.
4. On first GHCR publication, set the [container package](https://github.com/westernbear/Keepframe/pkgs/container/keepframe) visibility to **Public** so users can pull it anonymously. Check the README commands in clean environments before sharing them.

Update the repository website to the Pages URL once it serves the demo. Use [the social preview](assets/github-social-preview.png) in the repository settings.

## Launch and follow-up

- Lead with the [18-second comparison video](assets/keepframe-before-after.mp4) or the [19.6-second studio launch video](assets/keepframe-launch-studio.mp4). Link to the demo and include the `keepframe launch` command.
- Use the same 24–48-hour window for Show HN, relevant subreddits, and X. Aim for 12:00–17:00 UTC (21:00–02:00 KST). Check the posting rules for each community and answer questions during the first few hours.
- Send the [worked example](example.md) or a short walkthrough of measured motion to relevant developer newsletters. After the launch, check each Awesome list's eligibility and submission rules before submitting.
- Group user-facing improvements into releases every four to six weeks when there are changes worth announcing. Include a demo clip and release notes, and give new contributors a clearly scoped first task with a reproducible check. Aim to respond to external pull requests within 48 hours.

### Show HN draft

**Show HN: Keepframe turns 2D reference clips into editable motion graphics**

I built Keepframe to reuse motion from a flat reference clip. It measures the elements frame by frame, so I can replace the text while keeping the original timing, then export an MP4 or edit the result in After Effects. There is also a CLI that makes launch videos from a product URL and a reference clip.

Try the browser demo to inspect the measured layers and scrub the reference. The worked example shows the original clip next to an edit. I would like to hear which types of 2D clips you would try first. [Browser demo](https://westernbear.github.io/Keepframe/) · [Worked example](https://github.com/westernbear/Keepframe/blob/master/docs/example.md)

### First contribution to triage

**Document Chromium setup on macOS.** Reproduce the source install, open the local demo, and follow the worked example through MP4 export. Record the Python and macOS versions and add any platform-specific commands to the installation guide. Apply `documentation` and `good first issue` when filing.
