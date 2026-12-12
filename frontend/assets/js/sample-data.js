/*
  sample-data.js
  ---------------------------------------------------------------
  ALL the sample information shown in the starter lives here.
  Nothing is saved anywhere: this is a plain JavaScript object.

  To change the branch names, prices, amenities or rooms, edit this
  file and refresh the page. When the backend is built, this data
  will come from the database instead (see data.js).

  Bed status values:  "vacant" | "occupied" | "maintenance"
*/
window.SGL_SAMPLE = {
  brand: {
    name: "SGL",
    fullName: "SGL PG Rental Management",
  },

  // SGL has exactly two branches. The names are placeholders:
  // replace "Branch 1" and "Branch 2" with the real branch names.
  branches: [
    {
      id: "branch-1",
      name: "Branch 1",
      number: 1,
      summary: "The larger branch offers three meals daily, with vegetarian meals every day and non-veg on Wednesdays and Sundays.",
      address: "368, 4th Main Rd, B Block, AECS Layout, Brookefield, Bengaluru, Karnataka 560037",
      meals: "All three meals daily; veg every day, non-veg on Wednesdays and Sundays",
      roomTypes: [
        { key: "double", label: "Double sharing", bedsPerRoom: 2, rent: 10500, deposit: 10500, ac: false },
        { key: "triple", label: "Triple sharing", bedsPerRoom: 3, rent: 7500, deposit: 7500, ac: false },
        { key: "four", label: "Four sharing", bedsPerRoom: 4, rent: 6500, deposit: 6500, ac: false },
      ],
      amenities: [
        "Wi-Fi in every room",
        "Three meals a day",
        "Shared washing machine",
        "Refrigerator",
        "Self-cooking facilities",
        "Hot water",
        "Power backup",
        "CCTV at entrances",
        "Room cleaning twice a week",
      ],
      facilities: ["Lift", "Balcony in every room", "Biometric entry", "Terrace with seating", "Study room"],
      houseRules: [
        "No curfew",
        "Visitors only in the lobby, 9 am to 7 pm",
        "No smoking or alcohol on the premises",
        "One month's notice before moving out",
      ],
      rooms: [
        { number: "101", floor: 1, type: "four", beds: ["occupied", "vacant", "vacant", "vacant"] },
        { number: "102", floor: 1, type: "four", beds: ["vacant", "vacant", "vacant", "vacant"] },
        { number: "103", floor: 1, type: "double", beds: ["occupied", "occupied"] },
        { number: "104", floor: 1, type: "double", beds: ["occupied", "vacant"] },
        { number: "105", floor: 1, type: "double", beds: ["occupied", "occupied"] },
        { number: "106", floor: 1, type: "triple", beds: ["occupied", "occupied", "occupied"] },
        { number: "107", floor: 1, type: "triple", beds: ["maintenance", "maintenance", "maintenance"] },
        { number: "108", floor: 1, type: "triple", beds: ["occupied", "vacant", "occupied"] },
        { number: "109", floor: 1, type: "double", beds: ["occupied", "occupied"] },
        { number: "110", floor: 1, type: "double", beds: ["vacant", "occupied"] },
        { number: "201", floor: 2, type: "four", beds: ["occupied", "vacant", "vacant", "vacant"] },
        { number: "202", floor: 2, type: "four", beds: ["occupied", "vacant", "vacant", "vacant"] },
        { number: "203", floor: 2, type: "double", beds: ["occupied", "occupied"] },
        { number: "204", floor: 2, type: "double", beds: ["occupied", "occupied"] },
        { number: "205", floor: 2, type: "double", beds: ["occupied", "vacant"] },
        { number: "206", floor: 2, type: "triple", beds: ["occupied", "occupied", "occupied"] },
        { number: "207", floor: 2, type: "triple", beds: ["occupied", "occupied", "vacant"] },
        { number: "208", floor: 2, type: "triple", beds: ["occupied", "occupied", "occupied"] },
        { number: "209", floor: 2, type: "double", beds: ["occupied", "occupied"] },
      ],
    },
    {
      id: "branch-2",
      name: "Branch 2",
      number: 2,
      summary: "A comfortable branch with three meals daily, four-sharing and a gym.",
      address: "364, 4th Main Rd, B Block, AECS Layout, Brookefield, Bengaluru, Karnataka 560037",
      meals: "All three meals daily; veg every day, non-veg on Wednesdays and Sundays",
      roomTypes: [
        { key: "double", label: "Double sharing", bedsPerRoom: 2, rent: 10500, deposit: 10500, ac: false },
        { key: "triple", label: "Triple sharing", bedsPerRoom: 3, rent: 7500, deposit: 7500, ac: false },
        { key: "four", label: "Four sharing", bedsPerRoom: 4, rent: 6500, deposit: 6500, ac: false },
      ],
      amenities: [
        "Wi-Fi in every room",
        "Three meals a day",
        "Shared washing machine",
        "Refrigerator",
        "Self-cooking facilities",
        "RO drinking water",
        "Power backup",
        "CCTV at entrances",
      ],
      facilities: ["No lift · stairs access", "One balcony room per floor", "Biometric entry", "Terrace with seating", "Small gym", "Shared kitchenette"],
      houseRules: [
        "No curfew",
        "Visitors only in the lobby, 9 am to 7 pm",
        "No smoking or alcohol on the premises",
        "One month's notice before moving out",
      ],
      rooms: [
        { number: "101", floor: 1, type: "double", beds: ["occupied", "occupied"] },
        { number: "102", floor: 1, type: "double", beds: ["occupied", "vacant"] },
        { number: "103", floor: 1, type: "double", beds: ["occupied", "occupied"] },
        { number: "104", floor: 1, type: "double", beds: ["occupied", "occupied"] },
        { number: "105", floor: 1, type: "double", beds: ["occupied", "occupied"] },
        { number: "106", floor: 1, type: "double", beds: ["maintenance", "maintenance"] },
        { number: "107", floor: 1, type: "four", beds: ["occupied", "occupied", "occupied", "vacant"] },
        { number: "201", floor: 2, type: "double", beds: ["occupied", "occupied"] },
        { number: "202", floor: 2, type: "double", beds: ["occupied", "occupied"] },
        { number: "203", floor: 2, type: "double", beds: ["vacant", "occupied"] },
        { number: "204", floor: 2, type: "double", beds: ["occupied", "occupied"] },
        { number: "205", floor: 2, type: "double", beds: ["occupied", "occupied"] },
        { number: "206", floor: 2, type: "double", beds: ["occupied", "vacant"] },
        { number: "207", floor: 2, type: "triple", beds: ["occupied", "occupied", "occupied"] },
      ],
    },
  ],

  // Shown on the resident dashboard preview. A made-up stay, not a real person.
  residentPreview: {
    branchId: "branch-1",
    room: "104",
    bed: "Bed B",
    roomType: "double",
    rentDueDay: 5, // rent is due on the 5th of every month
  },
};
