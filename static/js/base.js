// Año del pie de página.
document.getElementById("anio").textContent = new Date().getFullYear();

// Enlace activo en la barra: marca el de la sección en la que estamos (tema 3.5).
document.querySelectorAll("#menu-principal .nav-link").forEach((enlace) => {
  const ruta = new URL(enlace.href).pathname;
  if (window.location.pathname.startsWith(ruta)) {
    enlace.classList.add("active");
    enlace.setAttribute("aria-current", "page");
  }
});

console.log("Volante: base.js cargado");
