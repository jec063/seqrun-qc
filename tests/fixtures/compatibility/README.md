# Compatibility fixtures

`v0.1.0-custom.csv` was produced with the installed CLI from the v0.1.0 tag using its custom demo. The step config at `demo/custom/steps.json` is unchanged from that tag. The CSV uses LF line endings here.

```sh
seqrun-qc check demo/custom/samples.csv demo/custom/output \
  --config demo/custom/steps.json --report v0.1.0-custom.csv
```

The two v0.2.0 snapshots were produced with the installed CLI from the v0.2.0 tag using only its synthetic rerun demo. Both checks exit 1.

```sh
for run in before after; do
  seqrun-qc check demo/rerun/samples.csv "demo/rerun/$run" \
    --config demo/flat/steps.json --report "$run.csv" \
    --json-report "v0.2.0-$run.json" || test "$?" -eq 1
done
```

The gate compatibility test also uses `demo/rerun/gate-policy.json`, which is unchanged from v0.6.0.
