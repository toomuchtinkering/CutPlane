# Security policy

## Reporting a vulnerability

Please report security problems privately, not in a public issue. Write to
**toomuchtinkering@gmail.com** with "CutPlane security" in the subject, and include:

* what goes wrong, and what someone could do with it;
* the steps to reproduce it, with a small FreeCAD file if one is needed;
* the versions of CutPlane and FreeCAD, and your operating system.

CutPlane is maintained by one person in their spare time. Once the problem is
confirmed, it is fixed in a new release, and the release notes say what was wrong,
which versions have the problem and what to do about it. You are credited there if you
want to be.

Ordinary bugs belong in the
[issue tracker](https://github.com/toomuchtinkering/CutPlane/issues).

## Supported versions

| Version | Security fixes |
|---|---|
| the latest release | yes |
| older releases | no: please update to the latest one |

The Addon Manager offers the latest release as an update.

## What CutPlane does and does not do

* It makes no network connections and collects no data.
* It starts no other programs, and runs no code from the documents you open.
* It never changes the document. It stores only its own settings, in FreeCAD's user
  parameters.
* An error report in the Report view stays on your computer. It can contain file
  paths, so look it over before you post it.

A problem in FreeCAD itself, or in numpy or shapely, should go to that project.
