# Photon Cruncher Aurora 2.2.0

Open **Convert** to turn TDT tanks and blocks into MATLAB or Photon Cruncher
HDF5 recordings. Choose a destination folder, then open a converted file
directly in Align. Conversion preserves your originals and skips existing files.

- Keep A, B or C stream channels, use **A only** for a single fiber, or
  exclude individual streams and epocs by name.
- Split paired recordings into separate files for PRL, self-administration
  and VTO. Create PRL events or map one or both TTL groups to
  self-administration events.
- Save named conversion presets in the app and reuse them with
  `photon-cruncher-cli convert` on the same computer.
- Review failed filenames and the expected naming pattern before retrying.

Converted files include the source path and conversion settings. Review
this information before sharing recordings.

See the [conversion guide](https://github.com/oliver-brandon/photon-cruncher/blob/v2.2.0/docs/conversion.md)
for filename examples, event rules and CLI commands.
