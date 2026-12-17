(() => {
    const canvas = document.getElementById('bgCanvas3d');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');

    let w = canvas.width = window.innerWidth;
    let h = canvas.height = window.innerHeight;
    let mouseX = 0;
    let mouseY = 0;

    window.addEventListener('resize', () => {
        w = canvas.width = window.innerWidth;
        h = canvas.height = window.innerHeight;
    });

    window.addEventListener('mousemove', (e) => {
        mouseX = (e.clientX / w - 0.5) * 2;
        mouseY = (e.clientY / h - 0.5) * 2;
    });

    const stars = Array.from({ length: 130 }, () => ({
        x: (Math.random() - 0.5) * 2400,
        y: (Math.random() - 0.5) * 1600,
        z: Math.random() * 1400 + 200,
        color: ['#ffffff', '#7dd3fc', '#e879f9', '#fde68a'][Math.floor(Math.random() * 4)]
    }));

    const shards = Array.from({ length: 28 }, (_, i) => ({
        angle: (i / 28) * Math.PI * 2,
        radius: 130 + Math.random() * 210,
        yOffset: (Math.random() - 0.5) * 240,
        size: 6 + Math.random() * 14,
        speed: (0.2 + Math.random() * 0.45) * (i % 2 === 0 ? 1 : -1),
        rot: Math.random() * Math.PI,
        color: i % 3 === 0 ? 'rgba(0, 240, 255, 0.55)' : (i % 3 === 1 ? 'rgba(168, 85, 247, 0.5)' : 'rgba(244, 63, 94, 0.45)')
    }));

    const octaVerts = [
        [0, -1.45, 0],
        [1, 0, 0],
        [0, 0, 1],
        [-1, 0, 0],
        [0, 0, -1],
        [0, 1.45, 0]
    ];

    const octaFaces = [
        [0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 1],
        [5, 2, 1], [5, 3, 2], [5, 4, 3], [5, 1, 4]
    ];

    function project3D(x, y, z, cx, cy, fov) {
        const scale = fov / (fov + z);
        return {
            x: cx + x * scale,
            y: cy + y * scale,
            scale
        };
    }

    function rotatePoint(p, ax, ay, az) {
        let [x, y, z] = p;
        let cosY = Math.cos(ay), sinY = Math.sin(ay);
        let nx = x * cosY + z * sinY;
        let nz = -x * sinY + z * cosY;
        x = nx; z = nz;

        let cosX = Math.cos(ax), sinX = Math.sin(ax);
        let ny = y * cosX - z * sinX;
        nz = y * sinX + z * cosX;
        y = ny; z = nz;

        let cosZ = Math.cos(az), sinZ = Math.sin(az);
        nx = x * cosZ - y * sinZ;
        ny = x * sinZ + y * cosZ;
        return [nx, ny, nz];
    }

    function drawRiftCrystal(t, cx, cy) {
        const size = Math.min(w, h) * 0.14;
        const rotY = t * 0.65 + mouseX * 0.4;
        const rotX = Math.sin(t * 0.4) * 0.35 + mouseY * 0.3;
        const rotZ = 0.25;

        const transformed = octaVerts.map(v => {
            const r = rotatePoint([v[0] * size, v[1] * size, v[2] * size], rotX, rotY, rotZ);
            return { raw: r, proj: project3D(r[0], r[1], r[2] + 420, cx, cy, 520) };
        });

        const sortedFaces = octaFaces.map((f, idx) => {
            const avgZ = (transformed[f[0]].raw[2] + transformed[f[1]].raw[2] + transformed[f[2]].raw[2]) / 3;
            return { f, avgZ, idx };
        }).sort((a, b) => b.avgZ - a.avgZ);

        sortedFaces.forEach(({ f, avgZ, idx }) => {
            const p0 = transformed[f[0]].proj;
            const p1 = transformed[f[1]].proj;
            const p2 = transformed[f[2]].proj;

            ctx.beginPath();
            ctx.moveTo(p0.x, p0.y);
            ctx.lineTo(p1.x, p1.y);
            ctx.lineTo(p2.x, p2.y);
            ctx.closePath();

            const light = Math.max(0.25, Math.min(1, 0.65 - avgZ / (size * 2.2)));
            if (idx % 2 === 0) {
                ctx.fillStyle = `rgba(0, 240, 255, ${0.14 * light})`;
            } else {
                ctx.fillStyle = `rgba(168, 85, 247, ${0.18 * light})`;
            }
            ctx.fill();
            ctx.strokeStyle = idx < 4 ? 'rgba(0, 240, 255, 0.65)' : 'rgba(244, 63, 94, 0.55)';
            ctx.lineWidth = 1.4;
            ctx.stroke();
        });

        for (let ring = 0; ring < 2; ring++) {
            const rRadius = size * (1.55 + ring * 0.45);
            const segments = 48;
            ctx.beginPath();
            for (let i = 0; i <= segments; i++) {
                const a = (i / segments) * Math.PI * 2;
                let rx = Math.cos(a) * rRadius;
                let ry = Math.sin(a) * rRadius * 0.25;
                let rz = Math.sin(a) * rRadius;
                const rot = rotatePoint(
                    [rx, ry, rz],
                    ring === 0 ? 0.45 : -0.55,
                    t * (ring === 0 ? 0.5 : -0.35),
                    ring === 0 ? 0.3 : -0.35
                );
                const pr = project3D(rot[0], rot[1], rot[2] + 420, cx, cy, 520);
                if (i === 0) ctx.moveTo(pr.x, pr.y);
                else ctx.lineTo(pr.x, pr.y);
            }
            ctx.strokeStyle = ring === 0 ? 'rgba(0, 240, 255, 0.32)' : 'rgba(251, 191, 36, 0.28)';
            ctx.lineWidth = 1.5;
            ctx.stroke();
        }
    }

    function animate(now) {
        const t = now * 0.001;
        ctx.fillStyle = '#03040a';
        ctx.fillRect(0, 0, w, h);

        const cx = w * 0.78 - mouseX * 18;
        const cy = h * 0.34 - mouseY * 18;

        stars.forEach(s => {
            s.z -= 1.4;
            if (s.z <= 20) s.z = 1600;
            const p = project3D(s.x - mouseX * 90, s.y - mouseY * 90, s.z, w * 0.5, h * 0.5, 420);
            if (p.x >= 0 && p.x <= w && p.y >= 0 && p.y <= h) {
                const sz = Math.max(0.8, p.scale * 3.2);
                ctx.fillStyle = s.color;
                ctx.globalAlpha = Math.min(0.95, p.scale * 1.4);
                ctx.fillRect(p.x, p.y, sz, sz);
            }
        });
        ctx.globalAlpha = 1;

        shards.forEach(sh => {
            sh.angle += sh.speed * 0.012;
            const sx = Math.cos(sh.angle) * sh.radius;
            const sz = Math.sin(sh.angle) * sh.radius;
            const sy = sh.yOffset + Math.sin(t * 1.6 + sh.rot) * 14;
            const p = project3D(sx, sy, sz + 420, cx, cy, 520);
            const s = sh.size * p.scale;

            ctx.save();
            ctx.translate(p.x, p.y);
            ctx.rotate(t * sh.speed + sh.rot);
            ctx.fillStyle = sh.color;
            ctx.strokeStyle = 'rgba(255,255,255,0.35)';
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(0, -s);
            ctx.lineTo(s * 0.75, 0);
            ctx.lineTo(0, s);
            ctx.lineTo(-s * 0.75, 0);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
            ctx.restore();
        });

        drawRiftCrystal(t, cx, cy);
        requestAnimationFrame(animate);
    }

    requestAnimationFrame(animate);

    document.addEventListener('mousemove', (e) => {
        const cards = document.querySelectorAll('.item-box.clickable, .hero-inner');
        cards.forEach(card => {
            const rect = card.getBoundingClientRect();
            const inside = e.clientX >= rect.left && e.clientX <= rect.right &&
                           e.clientY >= rect.top && e.clientY <= rect.bottom;
            if (inside) {
                const dx = (e.clientX - rect.left) / rect.width - 0.5;
                const dy = (e.clientY - rect.top) / rect.height - 0.5;
                card.style.transform = `perspective(900px) rotateY(${dx * 8}deg) rotateX(${-dy * 8}deg) translateZ(6px)`;
            } else {
                card.style.transform = '';
            }
        });
    });
})();
