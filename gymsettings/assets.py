"""Front-end libraries: CDN URL + local copy path (static/vendor/...).

`python manage.py fetch_assets` downloads them once; after that the system needs no internet
(load-shedding / no-internet friendly). If a local file is missing we fall back to the CDN.
"""
ASSETS = {
    "bootstrap_css": ("https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css", "bootstrap/bootstrap.min.css"),
    "bootstrap_js": ("https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js", "bootstrap/bootstrap.bundle.min.js"),
    "icons_css": ("https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css", "bootstrap-icons/bootstrap-icons.min.css"),
    "aos_css": ("https://cdn.jsdelivr.net/npm/aos@2.3.4/dist/aos.css", "aos/aos.css"),
    "aos_js": ("https://cdn.jsdelivr.net/npm/aos@2.3.4/dist/aos.js", "aos/aos.js"),
    "animate_css": ("https://cdnjs.cloudflare.com/ajax/libs/animate.css/4.1.1/animate.min.css", "animate/animate.min.css"),
    "sweetalert_js": ("https://cdn.jsdelivr.net/npm/sweetalert2@11.10.5/dist/sweetalert2.all.min.js", "sweetalert2/sweetalert2.all.min.js"),
    "countup_js": ("https://cdn.jsdelivr.net/npm/countup.js@2.8.0/dist/countUp.umd.js", "countup/countUp.umd.js"),
    "tilt_js": ("https://cdn.jsdelivr.net/npm/vanilla-tilt@1.8.1/dist/vanilla-tilt.min.js", "vanilla-tilt/vanilla-tilt.min.js"),
    "chart_js": ("https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js", "chartjs/chart.umd.min.js"),
    "gsap_js": ("https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js", "gsap/gsap.min.js"),
    "scrolltrigger_js": ("https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/ScrollTrigger.min.js", "gsap/ScrollTrigger.min.js"),
    "typed_js": ("https://cdn.jsdelivr.net/npm/typed.js@2.1.0/dist/typed.umd.js", "typed/typed.umd.js"),
    "qrcode_js": ("https://unpkg.com/html5-qrcode@2.3.8/html5-qrcode.min.js", "html5-qrcode/html5-qrcode.min.js"),
    "lottie_js": ("https://cdnjs.cloudflare.com/ajax/libs/lottie-web/5.12.2/lottie.min.js", "lottie/lottie.min.js"),
    "fonts_css": ("https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Poppins:wght@300;400;500;600;700&display=swap", "fonts/fonts.css"),
}

# extra files referenced from inside CSS (relative URLs)
EXTRA = {
    "bootstrap-icons/fonts/bootstrap-icons.woff2": "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/fonts/bootstrap-icons.woff2",
    "bootstrap-icons/fonts/bootstrap-icons.woff": "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/fonts/bootstrap-icons.woff",
}
