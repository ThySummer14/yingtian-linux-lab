source /lab/guest/work.vim
if index(['ordinary', 'preserve', 'swap'], $LAB_CASE) >= 0
    set directory=. swapfile
endif
if $LAB_CASE ==# 'swap'
    set updatecount=1 updatetime=250
endif
call writefile([printf('%d %d %d', &swapfile, &updatecount, &updatetime)], '.policy')
