// FindIt Client-side Enhancements & Mobile Navigation

document.addEventListener('DOMContentLoaded', () => {
  // Mobile 3-Dash Dropdown Toggle
  const mobileMenuBtn = document.getElementById('mobileMenuBtn');
  const mobileDropdownMenu = document.getElementById('mobileDropdownMenu');

  if (mobileMenuBtn && mobileDropdownMenu) {
    mobileMenuBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      mobileDropdownMenu.classList.toggle('is-active');
    });

    // Close mobile dropdown when clicking outside
    document.addEventListener('click', (e) => {
      if (!mobileMenuBtn.contains(e.target) && !mobileDropdownMenu.contains(e.target)) {
        mobileDropdownMenu.classList.remove('is-active');
      }
    });
  }

  // Focus search input when pressing '/'
  const searchInput = document.querySelector('.search-input');
  if (searchInput) {
    document.addEventListener('keydown', (e) => {
      if (e.key === '/' && document.activeElement !== searchInput && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
        e.preventDefault();
        searchInput.focus();
      }
    });
  }

  // Client-side file size and type validation (5MB max per PRD)
  const fileInputs = document.querySelectorAll('input[type="file"]');
  fileInputs.forEach(input => {
    input.addEventListener('change', (e) => {
      const file = e.target.files[0];
      if (file) {
        const maxSize = 5 * 1024 * 1024; // 5 MB
        if (file.size > maxSize) {
          alert('Error: File size exceeds the 5 MB limit. Please select a smaller photograph.');
          input.value = '';
          return;
        }

        const validExtensions = ['image/jpeg', 'image/png', 'image/webp'];
        if (!validExtensions.includes(file.type)) {
          alert('Error: Invalid file format. Only JPG, PNG, and WEBP images are permitted.');
          input.value = '';
          return;
        }
      }
    });
  });
});
