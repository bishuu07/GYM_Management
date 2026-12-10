/* Province -> District cascading dropdown (77 districts). Municipality stays free text with suggestions. */
window.NEPAL_DISTRICTS = {
  Koshi: ["Bhojpur", "Dhankuta", "Ilam", "Jhapa", "Khotang", "Morang", "Okhaldhunga", "Panchthar", "Sankhuwasabha", "Solukhumbu", "Sunsari", "Taplejung", "Terhathum", "Udayapur"],
  Madhesh: ["Bara", "Dhanusha", "Mahottari", "Parsa", "Rautahat", "Saptari", "Sarlahi", "Siraha"],
  Bagmati: ["Bhaktapur", "Chitwan", "Dhading", "Dolakha", "Kathmandu", "Kavrepalanchok", "Lalitpur", "Makwanpur", "Nuwakot", "Ramechhap", "Rasuwa", "Sindhuli", "Sindhupalchok"],
  Gandaki: ["Baglung", "Gorkha", "Kaski", "Lamjung", "Manang", "Mustang", "Myagdi", "Nawalpur", "Parbat", "Syangja", "Tanahun"],
  Lumbini: ["Arghakhanchi", "Banke", "Bardiya", "Dang", "Eastern Rukum", "Gulmi", "Kapilvastu", "Palpa", "Parasi", "Pyuthan", "Rolpa", "Rupandehi"],
  Karnali: ["Dailekh", "Dolpa", "Humla", "Jajarkot", "Jumla", "Kalikot", "Mugu", "Salyan", "Surkhet", "Western Rukum"],
  Sudurpashchim: ["Achham", "Baitadi", "Bajhang", "Bajura", "Dadeldhura", "Darchula", "Doti", "Kailali", "Kanchanpur"]
};
window.NEPAL_CITIES = ["Kathmandu Metropolitan City", "Lalitpur Metropolitan City", "Bhaktapur Municipality", "Pokhara Metropolitan City",
  "Bharatpur Metropolitan City", "Biratnagar Metropolitan City", "Birgunj Metropolitan City", "Butwal Sub-Metropolitan City",
  "Dharan Sub-Metropolitan City", "Itahari Sub-Metropolitan City", "Hetauda Sub-Metropolitan City", "Janakpur Sub-Metropolitan City",
  "Nepalgunj Sub-Metropolitan City", "Dhangadhi Sub-Metropolitan City", "Ghorahi Sub-Metropolitan City", "Tulsipur Sub-Metropolitan City",
  "Kirtipur Municipality", "Madhyapur Thimi Municipality", "Budhanilkantha Municipality", "Tokha Municipality", "Kageshwori Manohara Municipality",
  "Tarakeshwar Municipality", "Chandragiri Municipality", "Godawari Municipality", "Damak Municipality", "Birtamod Municipality", "Mechinagar Municipality",
  "Siddharthanagar Municipality", "Tilottama Municipality", "Birendranagar Municipality", "Bhimdatta Municipality", "Banepa Municipality", "Dhulikhel Municipality"];

window.initAddress = function (provinceSel, districtSel, municipalityInput) {
  const province = document.querySelector(provinceSel), district = document.querySelector(districtSel);
  if (!province || !district) return;
  const current = district.value;
  const select = document.createElement("select");
  select.className = "form-select";
  select.name = district.name;
  select.id = district.id;
  district.replaceWith(select);
  function fill() {
    const list = window.NEPAL_DISTRICTS[province.value] || [].concat(...Object.values(window.NEPAL_DISTRICTS)).sort();
    select.innerHTML = '<option value="">---------</option>' + list.map((d) => `<option ${d === current ? "selected" : ""}>${d}</option>`).join("");
    if (current && !list.includes(current)) select.insertAdjacentHTML("beforeend", `<option selected>${current}</option>`);
  }
  province.addEventListener("change", fill);
  fill();
  const muni = document.querySelector(municipalityInput);
  if (muni) {
    const dl = document.createElement("datalist");
    dl.id = "cityList";
    dl.innerHTML = window.NEPAL_CITIES.map((c) => `<option value="${c}">`).join("");
    document.body.appendChild(dl);
    muni.setAttribute("list", "cityList");
  }
};
