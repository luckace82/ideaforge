#!/usr/bin/env bash
# Runs a command. If it fails, the end of its output becomes a note on the run page.
"$@" 2>&1 | tee output.txt
code=${PIPESTATUS[0]}
kind=notice; [[ $code == 0 ]] || kind=error
text=$(tail -n 25 output.txt | tail -c 3000)
text=${text//'%'/'%25'}; text=${text//$'\r'/}; text=${text//$'\n'/'%0A'}
echo "::$kind title=$(basename "$1")::$text"
exit "$code"
