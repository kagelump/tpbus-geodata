// stdin -> stdout, Brotli quality 11, 16 MiB window (node's zlib; no extra install)
const z = require('zlib');
const chunks = [];
process.stdin.on('data', c => chunks.push(c));
process.stdin.on('end', () => {
  const b = Buffer.concat(chunks);
  const P = z.constants;
  process.stdout.write(z.brotliCompressSync(b, { params: { [P.BROTLI_PARAM_QUALITY]: 11, [P.BROTLI_PARAM_LGWIN]: 24, [P.BROTLI_PARAM_SIZE_HINT]: b.length } }));
});
