const fs = require('fs');
const path = require('path');

const targetDir = path.join(__dirname, '..', 'static', 'vendor');

if (!fs.existsSync(targetDir)) {
  fs.mkdirSync(targetDir, { recursive: true });
}

const filesToCopy = [
  {
    src: path.join(__dirname, '..', 'node_modules', 'bootstrap', 'dist', 'css', 'bootstrap.min.css'),
    dest: path.join(targetDir, 'bootstrap.min.css'),
    required: true
  },
  {
    src: path.join(__dirname, '..', 'node_modules', 'bootstrap', 'dist', 'css', 'bootstrap.min.css.map'),
    dest: path.join(targetDir, 'bootstrap.min.css.map'),
    required: false
  },
  {
    src: path.join(__dirname, '..', 'node_modules', 'bootstrap', 'dist', 'js', 'bootstrap.bundle.min.js'),
    dest: path.join(targetDir, 'bootstrap.bundle.min.js'),
    required: true
  },
  {
    src: path.join(__dirname, '..', 'node_modules', 'bootstrap', 'dist', 'js', 'bootstrap.bundle.min.js.map'),
    dest: path.join(targetDir, 'bootstrap.bundle.min.js.map'),
    required: false
  },
  {
    src: path.join(__dirname, '..', 'node_modules', 'chart.js', 'dist', 'chart.umd.min.js'),
    fallback: path.join(__dirname, '..', 'node_modules', 'chart.js', 'dist', 'chart.umd.js'),
    dest: path.join(targetDir, 'chart.umd.min.js'),
    required: true
  },
  {
    src: path.join(__dirname, '..', 'node_modules', 'chart.js', 'dist', 'chart.umd.min.js.map'),
    fallback: path.join(__dirname, '..', 'node_modules', 'chart.js', 'dist', 'chart.umd.js.map'),
    dest: path.join(targetDir, 'chart.umd.min.js.map'),
    required: false
  }
];

filesToCopy.forEach(({ src, fallback, dest, required }) => {
  let sourcePath = src;
  if (!fs.existsSync(sourcePath) && fallback && fs.existsSync(fallback)) {
    sourcePath = fallback;
  }
  if (fs.existsSync(sourcePath)) {
    fs.copyFileSync(sourcePath, dest);
    console.log(`Copied ${path.basename(sourcePath)} -> ${dest}`);
  } else if (required) {
    console.error(`Required file not found: ${src}`);
    process.exit(1);
  }
});

console.log('Vendor assets copied successfully.');
