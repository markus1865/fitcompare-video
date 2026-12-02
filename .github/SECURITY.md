# Security Policy

## Supported versions

The `main` branch receives security fixes. Use the newest commit.

## Report a vulnerability

1. Do not open a public issue.
2. Use GitHub private vulnerability reporting:
   https://github.com/markus1865/fitcompare-video/security/advisories/new
3. Include the affected option or function, the steps to reproduce, and the
   impact.
4. Expect a reply within 7 days.
5. Do not publish the details before a fix is available.

## Scope

This project is a Python command line tool. It reads FIT, GPX, and TCX files and
writes video and image files. A report is in scope when it shows code execution
from a crafted input file, path traversal, unsafe temporary file use, or a
leaked secret. Examples are an input file that runs code, an output path that
writes outside the given folder, a temporary file that another user can change,
or a token or key in the repository.
