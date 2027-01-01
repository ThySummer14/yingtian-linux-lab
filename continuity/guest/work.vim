" The fixture observes Vim. Only the virtual keyboard edits and saves demo.py.
set termguicolors noswapfile noautoread
let s:colors = {'0': '#126a9b', '1': '#199643', '3': '#a21d6e', '5': '#ef9428', '7': '#6127ba', '8': '#2a929c', '9': '#c03633'}
function! Observe()
    let digit = getline(1)[8]
    execute 'highlight Normal guifg=#ffffff guibg=' . get(s:colors, digit, '#ff0000')
    redraw!
    call writefile([printf('%d %d %s', getpid(), &modified, getline(1))], '.' . $LAB_CASE . '-events', 'a')
endfunction
autocmd VimEnter * call cursor(1, 9) | call Observe()
autocmd TextChanged * call Observe()
